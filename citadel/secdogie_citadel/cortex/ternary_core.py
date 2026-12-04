"""1.58-Bit Ternary Sparse Core + High-Dim Coordinates + Mode B Pipeline Parallelism.

Implements the neural scaling architecture specified in ``docs/NEXT_GEN_ARCHITECTURE.md``:

1. **1.58-Bit Ternary Weights (``{-1, 0, +1}``)** with 2-bit packing (4 weights/byte, 16x
   smaller than float32) and **multiplication-free** forward execution:
   ``y = scale * (sum_{W=+1} x - sum_{W=-1} x) + bias``.
2. **Binary Export Format (``SDT158\\x00``)**: compact cross-platform binary layout readable
   both by Python/CPU and by ``site/coral-engine.js`` in browser/Cloudflare Workers.
3. **High-Dimensional Coordinate Store (``HighDimCoordStore``)**: supports 1,024 / 2,048 /
   4,096-bit packed binary vectors (128 / 256 / 512 bytes/entry) with vectorized ``XOR + POPCNT``
   retrieval.
4. **Mode B Fault-Tolerant Pipeline Parallelism (``TernaryPipelineMesh``)**: splits an $L$-layer
   ``TernarySparseNet`` across $K$ online owned devices, transmits 8-bit block-quantized
   activations signed with Ed25519 DIDs, and transparently hot-rebalances layers if any peer
   drops mid-flight.

Zero regular expressions, zero third-party pretrained weights (passes ``test_no_text.py``).
"""
from __future__ import annotations

import base64
import hashlib
import heapq
import struct
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np
from secdogie_identity import Allowlist, Identity, sign_payload, verify_payload

MAGIC_SDT158 = b"SDT158\x00\x01"
MAGIC_SDT158_V2 = b"SDT158\x00\x02"
ALLOWED_COORD_DIMS = (1024, 2048, 4096)

_POPCNT_LUT = np.array([bin(i).count("1") for i in range(256)], dtype=np.uint8)
_POW3_5 = np.array([1, 3, 9, 27, 81], dtype=np.uint16)


def _build_base3_decode_lut() -> np.ndarray:
    """Precompute 243x5 int8 lookup table mapping one 5-in-1 byte to 5 ternary weights {-1, 0, +1}."""
    lut = np.zeros((256, 5), dtype=np.int8)
    code_to_val = (0, 1, -1)
    for b in range(243):
        v = b
        for pos in range(5):
            lut[b, pos] = code_to_val[v % 3]
            v //= 3
    return lut


_BASE3_DECODE_LUT = _build_base3_decode_lut()


# ---------------------------------------------------------------------------
# 1. Ternary Packing: 2-bit (SDT158 v1) & 5-in-1 Base-3 + Block Entropy (SDT158 v2)
# ---------------------------------------------------------------------------


def quantize_ternary_absmean(weights: np.ndarray) -> tuple[np.ndarray, float]:
    """BitNet b1.58 absmean quantization -> ``(w_int8 in {-1, 0, +1}, scale)``."""
    arr = np.asarray(weights, dtype=np.float32)
    scale = float(np.mean(np.abs(arr)))
    if scale < 1e-8:
        return np.zeros(arr.shape, dtype=np.int8), 1.0
    q = np.clip(np.round(arr / scale), -1.0, 1.0).astype(np.int8)
    return q, scale


def pack_ternary_2bit(w_ternary: np.ndarray) -> bytes:
    """Pack an int8 array with values in ``{-1, 0, +1}`` into 2 bits per weight (4 per byte).

    Encoding: ``0 -> 0b00``, ``+1 -> 0b01``, ``-1 -> 0b10``.
    """
    flat = np.asarray(w_ternary, dtype=np.int8).ravel()
    codes = np.zeros(flat.size, dtype=np.uint8)
    codes[flat > 0] = 1
    codes[flat < 0] = 2
    pad = (-codes.size) % 4
    if pad:
        codes = np.concatenate([codes, np.zeros(pad, dtype=np.uint8)])
    grouped = codes.reshape(-1, 4)
    packed = (
        grouped[:, 0]
        | (grouped[:, 1] << 2)
        | (grouped[:, 2] << 4)
        | (grouped[:, 3] << 6)
    ).astype(np.uint8)
    return packed.tobytes()


def unpack_ternary_2bit(raw: bytes | memoryview, shape: tuple[int, ...]) -> np.ndarray:
    """Unpack 2-bit packed ternary weights back into ``int8`` array of ``{-1, 0, +1}``."""
    total = 1
    for dim in shape:
        total *= int(dim)
    packed = np.frombuffer(raw, dtype=np.uint8)
    c0 = packed & 0x03
    c1 = (packed >> 2) & 0x03
    c2 = (packed >> 4) & 0x03
    c3 = (packed >> 6) & 0x03
    codes = np.stack([c0, c1, c2, c3], axis=1).ravel()[:total]
    out = np.zeros(total, dtype=np.int8)
    out[codes == 1] = 1
    out[codes == 2] = -1
    return out.reshape(shape)


def pack_ternary_5in1(w_ternary: np.ndarray) -> bytes:
    """Pack 5 ternary weights ``{-1, 0, +1}`` into 1 ``uint8`` byte (``3^5 = 243 <= 256``).

    Achieves exact lossless **1.60 bits/weight** (10x smaller than FP16, 20x smaller than FP32).
    Trit mapping: ``0 -> 0``, ``+1 -> 1``, ``-1 -> 2``.
    """
    flat = np.asarray(w_ternary, dtype=np.int8).ravel()
    if flat.size == 0:
        return b""
    codes = np.zeros(flat.size, dtype=np.uint16)
    codes[flat > 0] = 1
    codes[flat < 0] = 2
    pad = (-codes.size) % 5
    if pad:
        codes = np.concatenate([codes, np.zeros(pad, dtype=np.uint16)])
    grouped = codes.reshape(-1, 5)
    packed = (grouped @ _POW3_5).astype(np.uint8)
    return packed.tobytes()


def unpack_ternary_5in1(raw: bytes | memoryview, shape: tuple[int, ...]) -> np.ndarray:
    """Unpack 5-in-1 base-3 packed ternary bytes back into ``int8`` array of ``{-1, 0, +1}``."""
    total = 1
    for dim in shape:
        total *= int(dim)
    if total == 0:
        return np.zeros(shape, dtype=np.int8)
    packed = np.frombuffer(raw, dtype=np.uint8)
    decoded = _BASE3_DECODE_LUT[packed].ravel()[:total]
    return decoded.reshape(shape).copy()


def _build_canonical_lengths(freqs: dict[int, int]) -> dict[int, int]:
    """Compute canonical Huffman code bit-lengths for non-zero-frequency symbols."""
    if not freqs:
        return {}
    if len(freqs) == 1:
        sym = next(iter(freqs))
        return {sym: 1}
    heap: list[tuple[int, int, object]] = []
    uid = 0
    for sym, count in sorted(freqs.items()):
        heapq.heappush(heap, (int(count), uid, sym))
        uid += 1
    while len(heap) > 1:
        c1, _, n1 = heapq.heappop(heap)
        c2, _, n2 = heapq.heappop(heap)
        heapq.heappush(heap, (c1 + c2, uid, (n1, n2)))
        uid += 1
    lengths: dict[int, int] = {}
    stack: list[tuple[object, int]] = [(heap[0][2], 0)]
    while stack:
        node, depth = stack.pop()
        if isinstance(node, int):
            lengths[node] = max(1, depth)
        else:
            left, right = node
            stack.append((left, depth + 1))
            stack.append((right, depth + 1))
    return lengths


def _canonical_codes_from_lengths(lengths: dict[int, int]) -> dict[int, tuple[int, int]]:
    """Assign deterministic canonical Huffman codes ``{sym: (code_int, bit_len)}``."""
    ordered = sorted(lengths.items(), key=lambda kv: (kv[1], kv[0]))
    codes: dict[int, tuple[int, int]] = {}
    code = 0
    prev_len = 0
    for sym, blen in ordered:
        if blen > prev_len:
            code <<= blen - prev_len
            prev_len = blen
        codes[sym] = (code, blen)
        code += 1
    return codes


_POW3_3 = np.array([1, 3, 9], dtype=np.uint16)


def _build_base3_3_decode_lut() -> np.ndarray:
    lut = np.zeros((32, 3), dtype=np.int8)
    code_to_val = (0, 1, -1)
    for b in range(27):
        v = b
        for pos in range(3):
            lut[b, pos] = code_to_val[v % 3]
            v //= 3
    return lut


_BASE3_3_DECODE_LUT = _build_base3_3_decode_lut()


def _pack_ternary_3in1_syms(flat: np.ndarray) -> bytes:
    codes = np.zeros(flat.size, dtype=np.uint16)
    codes[flat > 0] = 1
    codes[flat < 0] = 2
    pad = (-codes.size) % 3
    if pad:
        codes = np.concatenate([codes, np.zeros(pad, dtype=np.uint16)])
    return (codes.reshape(-1, 3) @ _POW3_3).astype(np.uint8).tobytes()


def _unpack_ternary_3in1_syms(syms: bytes | bytearray, n_weights: int) -> np.ndarray:
    packed = np.frombuffer(syms, dtype=np.uint8)
    return _BASE3_3_DECODE_LUT[packed].ravel()[:n_weights].copy()


def _huffman_encode_syms(raw_syms: bytes, alphabet_size: int) -> bytes | None:
    counts = np.bincount(np.frombuffer(raw_syms, dtype=np.uint8), minlength=alphabet_size)
    nz_syms = np.flatnonzero(counts)
    freqs = {int(s): int(counts[int(s)]) for s in nz_syms}
    lengths = _build_canonical_lengths(freqs)
    if not lengths or max(lengths.values()) > 15:
        return None
    codes = _canonical_codes_from_lengths(lengths)
    bit_buf = 0
    bit_cnt = 0
    stream = bytearray()
    for b in raw_syms:
        c_val, c_len = codes[b]
        bit_buf = (bit_buf << c_len) | c_val
        bit_cnt += c_len
        while bit_cnt >= 8:
            bit_cnt -= 8
            stream.append((bit_buf >> bit_cnt) & 0xFF)
    if bit_cnt > 0:
        stream.append((bit_buf << (8 - bit_cnt)) & 0xFF)

    # Nibble-pack code lengths (4 bits per symbol -> 14 bytes for 27-sym, 122 bytes for 243-sym)
    len_arr = [lengths.get(s, 0) for s in range(alphabet_size)]
    if len(len_arr) & 1:
        len_arr.append(0)
    nibbles = bytearray(len(len_arr) // 2)
    for i in range(0, len(len_arr), 2):
        nibbles[i >> 1] = (len_arr[i] & 0x0F) | ((len_arr[i + 1] & 0x0F) << 4)
    return struct.pack("<I", len(raw_syms)) + bytes(nibbles) + bytes(stream)


def _huffman_decode_syms(mv: memoryview, alphabet_size: int) -> bytearray:
    (n_syms_out,) = struct.unpack_from("<I", mv, 0)
    nib_bytes = (alphabet_size + 1) // 2
    nib_mv = mv[4 : 4 + nib_bytes]
    lengths: dict[int, int] = {}
    for s in range(alphabet_size):
        b = int(nib_mv[s >> 1])
        blen = (b & 0x0F) if (s & 1) == 0 else ((b >> 4) & 0x0F)
        if blen > 0:
            lengths[s] = blen
    codes = _canonical_codes_from_lengths(lengths)
    max_len = max(lengths.values())
    by_len: list[dict[int, int]] = [{} for _ in range(max_len + 1)]
    for sym, (c_val, c_len) in codes.items():
        by_len[c_len][c_val] = sym

    out_syms = bytearray(n_syms_out)
    out_idx = 0
    code_acc = 0
    cur_len = 0
    for byte_val in mv[4 + nib_bytes :]:
        for shift in (7, 6, 5, 4, 3, 2, 1, 0):
            code_acc = (code_acc << 1) | ((byte_val >> shift) & 1)
            cur_len += 1
            sym_hit = by_len[cur_len].get(code_acc)
            if sym_hit is not None:
                out_syms[out_idx] = sym_hit
                out_idx += 1
                code_acc = 0
                cur_len = 0
                if out_idx == n_syms_out:
                    return out_syms
    if out_idx != n_syms_out:
        raise ValueError(f"truncated SDT158 v2 Huffman block: decoded {out_idx}/{n_syms_out} symbols")
    return out_syms


def compress_sdt158_v2_block(w_ternary: np.ndarray) -> bytes:
    """Two-stage lossless SDT158 v2 block compression: 5-in-1 / 3-in-1 + Canonical Huffman.

    Automatically picks the strictly smallest lossless representation per block:
      - ``codec == 0``: raw 5-in-1 Base-3 packing (1.60 bits/weight)
      - ``codec == 1``: 5-in-1 (243-sym) + nibble-packed Canonical Huffman
      - ``codec == 2``: 3-in-1 (27-sym, 14 B header) + nibble-packed Canonical Huffman
    """
    flat = np.asarray(w_ternary, dtype=np.int8).ravel()
    n_weights = int(flat.size)
    if n_weights == 0:
        return struct.pack("<BI", 0, 0)

    raw_5in1 = pack_ternary_5in1(flat)
    candidates: list[bytes] = [struct.pack("<BI", 0, n_weights) + raw_5in1]

    h5 = _huffman_encode_syms(raw_5in1, 243)
    if h5 is not None:
        candidates.append(struct.pack("<BI", 1, n_weights) + h5)

    raw_3in1 = _pack_ternary_3in1_syms(flat)
    h3 = _huffman_encode_syms(raw_3in1, 27)
    if h3 is not None:
        candidates.append(struct.pack("<BI", 2, n_weights) + h3)

    return min(candidates, key=len)


def decompress_sdt158_v2_block(raw: bytes | memoryview, shape: tuple[int, ...] | None = None) -> np.ndarray:
    """Losslessly decode a single SDT158 v2 compressed block back into ``int8 {-1, 0, +1}``."""
    mv = memoryview(raw)
    codec, n_weights = struct.unpack_from("<BI", mv, 0)
    body = mv[5:]
    if n_weights == 0:
        target = shape if shape is not None else (0,)
        return np.zeros(target, dtype=np.int8)
    if codec == 0:
        out = unpack_ternary_5in1(body, (n_weights,))
    elif codec == 1:
        syms = _huffman_decode_syms(body, 243)
        out = unpack_ternary_5in1(syms, (n_weights,))
    elif codec == 2:
        syms = _huffman_decode_syms(body, 27)
        out = _unpack_ternary_3in1_syms(syms, n_weights)
    else:
        raise ValueError(f"unsupported SDT158 v2 block codec: {codec}")
    return out.reshape(shape) if shape is not None else out


# ---------------------------------------------------------------------------
# 2. 8-Bit Block Activation Quantization (for CPU cache & P2P pipeline hops)
# ---------------------------------------------------------------------------


def quantize_int8_block(x: np.ndarray) -> tuple[np.ndarray, float]:
    """Symmetric per-vector int8 activation quantization ``[-127, 127]``."""
    arr = np.asarray(x, dtype=np.float32)
    max_abs = float(np.max(np.abs(arr))) if arr.size else 0.0
    if max_abs < 1e-8:
        return np.zeros(arr.shape, dtype=np.int8), 1.0
    scale = max_abs / 127.0
    q = np.clip(np.round(arr / scale), -127.0, 127.0).astype(np.int8)
    return q, scale


def dequantize_int8_block(q: np.ndarray, scale: float) -> np.ndarray:
    return np.asarray(q, dtype=np.float32) * float(scale)


# ---------------------------------------------------------------------------
# 3. Multiplication-Free TernaryLinear & TernarySparseNet
# ---------------------------------------------------------------------------


class TernaryLinear:
    """1.58-bit ternary linear projection with multiplication-free addition/subtraction kernel."""

    def __init__(
        self,
        in_dim: int,
        out_dim: int,
        *,
        w_ternary: np.ndarray | None = None,
        scale: float = 1.0,
        bias: np.ndarray | None = None,
        seed: int = 0,
        sparsity: float = 0.55,
    ) -> None:
        self.in_dim = int(in_dim)
        self.out_dim = int(out_dim)
        if w_ternary is not None:
            w = np.asarray(w_ternary, dtype=np.int8)
            if w.shape != (self.out_dim, self.in_dim):
                raise ValueError(f"expected weight shape {(self.out_dim, self.in_dim)}, got {w.shape}")
            self._w_ternary = np.clip(w, -1, 1).astype(np.int8)
            self.scale = float(scale)
        else:
            rng = np.random.default_rng(seed)
            u = rng.random((self.out_dim, self.in_dim))
            w = np.zeros((self.out_dim, self.in_dim), dtype=np.int8)
            nz = max(0.05, min(0.95, 1.0 - float(sparsity)))
            w[u < nz / 2.0] = 1
            w[(u >= nz / 2.0) & (u < nz)] = -1
            self._w_ternary = w
            self.scale = float(scale) / max(1.0, float(np.sqrt(max(1.0, self.in_dim * nz))))
        self.bias = (
            np.asarray(bias, dtype=np.float32).reshape(self.out_dim)
            if bias is not None
            else np.zeros(self.out_dim, dtype=np.float32)
        )
        self._packed = pack_ternary_2bit(self._w_ternary)
        self._pos_indices: list[np.ndarray] = []
        self._neg_indices: list[np.ndarray] = []
        self._rebuild_sparse_indices()

    def _rebuild_sparse_indices(self) -> None:
        """Precompute sparse +1 / -1 index lists so forward uses ONLY gather + sum/sub (zero multiplies)."""
        self._pos_indices = [np.flatnonzero(self._w_ternary[r] == 1) for r in range(self.out_dim)]
        self._neg_indices = [np.flatnonzero(self._w_ternary[r] == -1) for r in range(self.out_dim)]
        self._packed = pack_ternary_2bit(self._w_ternary)

    @property
    def packed_bytes(self) -> bytes:
        return self._packed

    @property
    def weight_sparsity(self) -> float:
        return float(np.mean(self._w_ternary == 0))

    @property
    def weights_ternary(self) -> np.ndarray:
        return self._w_ternary.copy()

    @classmethod
    def from_float(cls, w_float: np.ndarray, bias: np.ndarray | None = None) -> TernaryLinear:
        w_q, scale = quantize_ternary_absmean(w_float)
        out_dim, in_dim = w_q.shape
        return cls(in_dim, out_dim, w_ternary=w_q, scale=scale, bias=bias)

    def forward_mulfree(self, x: np.ndarray) -> np.ndarray:
        """Pure addition/subtraction matrix-vector or batched forward pass (zero weight multiplications)."""
        arr = np.asarray(x, dtype=np.float32)
        single = arr.ndim == 1
        if single:
            arr = arr.reshape(1, -1)
        if arr.shape[1] != self.in_dim:
            raise ValueError(f"expected input dim {self.in_dim}, got {arr.shape[1]}")
        batch = arr.shape[0]
        out = np.empty((batch, self.out_dim), dtype=np.float32)
        for r in range(self.out_dim):
            pos = self._pos_indices[r]
            neg = self._neg_indices[r]
            acc = np.zeros(batch, dtype=np.float32)
            if pos.size:
                acc += np.sum(arr[:, pos], axis=1)
            if neg.size:
                acc -= np.sum(arr[:, neg], axis=1)
            out[:, r] = acc
        if self.scale != 1.0:
            out *= self.scale
        out += self.bias
        return out[0] if single else out

    def forward(self, x: np.ndarray) -> np.ndarray:
        return self.forward_mulfree(x)

    def update_ternary_ste(self, x: np.ndarray, grad_out: np.ndarray, lr: float = 0.08) -> None:
        """Lightweight straight-through ternary update that keeps weights strictly in {-1, 0, +1}."""
        x_arr = np.asarray(x, dtype=np.float32).reshape(-1, self.in_dim)
        g_arr = np.asarray(grad_out, dtype=np.float32).reshape(-1, self.out_dim)
        latent = self._w_ternary.astype(np.float32) * self.scale
        grad_w = (g_arr.T @ x_arr) / max(1, x_arr.shape[0])
        latent -= float(lr) * grad_w
        self._w_ternary, self.scale = quantize_ternary_absmean(latent)
        self.bias -= float(lr) * np.mean(g_arr, axis=0)
        self._rebuild_sparse_indices()


class TernarySparseNet:
    """Multi-layer 1.58-bit ternary sparse neural core with binary ``SDT158`` serialization."""

    def __init__(self, layers: Sequence[TernaryLinear]) -> None:
        if not layers:
            raise ValueError("TernarySparseNet requires at least one TernaryLinear layer")
        for i in range(len(layers) - 1):
            if layers[i].out_dim != layers[i + 1].in_dim:
                raise ValueError(
                    f"layer {i} out_dim ({layers[i].out_dim}) != layer {i + 1} in_dim ({layers[i + 1].in_dim})"
                )
        self.layers: list[TernaryLinear] = list(layers)

    @classmethod
    def build(
        cls,
        dims: Sequence[int],
        *,
        seed: int = 42,
        sparsity: float = 0.55,
    ) -> TernarySparseNet:
        if len(dims) < 2:
            raise ValueError("dims must contain at least [in_dim, out_dim]")
        layers = [
            TernaryLinear(dims[i], dims[i + 1], seed=seed + i * 97, sparsity=sparsity)
            for i in range(len(dims) - 1)
        ]
        return cls(layers)

    @property
    def num_layers(self) -> int:
        return len(self.layers)

    @property
    def total_params(self) -> int:
        return sum(ly.in_dim * ly.out_dim for ly in self.layers)

    @property
    def packed_weight_bytes(self) -> int:
        return sum(len(ly.packed_bytes) for ly in self.layers)

    @property
    def compression_ratio_vs_fp32(self) -> float:
        fp32_bytes = self.total_params * 4
        return round(fp32_bytes / max(1, self.packed_weight_bytes), 2)

    def forward_range(self, x: np.ndarray, start: int, end: int) -> np.ndarray:
        """Execute layers ``[start, end)`` with sparse ReLU activation between hidden layers."""
        h = np.asarray(x, dtype=np.float32)
        last_idx = len(self.layers) - 1
        for idx in range(start, end):
            h = self.layers[idx].forward_mulfree(h)
            if idx < last_idx:
                # Sparse non-negative activation (ReLU)
                h = np.maximum(0.0, h)
        return h

    def forward(self, x: np.ndarray) -> np.ndarray:
        return self.forward_range(x, 0, len(self.layers))

    def save_binary(self) -> bytes:
        """Serialize into compact ``SDT158\\x00\\x01`` binary format (CPU & Browser JS compatible)."""
        buf = bytearray(MAGIC_SDT158)
        buf.extend(struct.pack("<H", len(self.layers)))
        for ly in self.layers:
            packed = ly.packed_bytes
            buf.extend(struct.pack("<IIfI", ly.in_dim, ly.out_dim, float(ly.scale), len(packed)))
            buf.extend(packed)
            buf.extend(ly.bias.astype("<f4").tobytes())
        return bytes(buf)

    def save_binary_v2(self, *, block_weights: int = 16384) -> bytes:
        """Serialize into ``SDT158\\x00\\x02`` (5-in-1 base-3 + block-parallel Canonical Huffman).

        Stores per-block byte offsets so individual weight blocks can be decoded in parallel
        or randomly accessed in O(1) without decompressing the entire model.
        """
        blk_sz = max(256, int(block_weights))
        buf = bytearray(MAGIC_SDT158_V2)
        buf.extend(struct.pack("<HI", len(self.layers), blk_sz))
        for ly in self.layers:
            flat = ly.weights_ternary.ravel()
            blocks: list[bytes] = []
            for start in range(0, flat.size, blk_sz):
                blocks.append(compress_sdt158_v2_block(flat[start : start + blk_sz]))
            offsets: list[int] = []
            cursor = 0
            for blk in blocks:
                offsets.append(cursor)
                cursor += len(blk)
            buf.extend(struct.pack("<IIfII", ly.in_dim, ly.out_dim, float(ly.scale), len(blocks), cursor))
            for off in offsets:
                buf.extend(struct.pack("<I", off))
            for blk in blocks:
                buf.extend(blk)
            buf.extend(ly.bias.astype("<f4").tobytes())
        return bytes(buf)

    @classmethod
    def load_binary_v2(cls, raw: bytes | memoryview) -> TernarySparseNet:
        """Losslessly deserialize an ``SDT158\\x00\\x02`` checkpoint."""
        mv = memoryview(raw)
        if bytes(mv[:8]) != MAGIC_SDT158_V2:
            raise ValueError("invalid SDT158 v2 header magic")
        pos = 8
        num_layers, _blk_sz = struct.unpack_from("<HI", mv, pos)
        pos += 6
        layers: list[TernaryLinear] = []
        for _ in range(num_layers):
            in_dim, out_dim, scale, num_blocks, total_payload = struct.unpack_from("<IIfII", mv, pos)
            pos += 20
            offsets = list(struct.unpack_from(f"<{num_blocks}I", mv, pos))
            pos += 4 * num_blocks
            payload_mv = mv[pos : pos + total_payload]
            pos += total_payload
            chunks: list[np.ndarray] = []
            for bi in range(num_blocks):
                b_start = offsets[bi]
                b_end = offsets[bi + 1] if bi + 1 < num_blocks else total_payload
                chunks.append(decompress_sdt158_v2_block(payload_mv[b_start:b_end]))
            w_flat = np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.int8)
            w_t = w_flat.reshape((out_dim, in_dim))
            bias_len = out_dim * 4
            bias = np.frombuffer(mv[pos : pos + bias_len], dtype="<f4").astype(np.float32).copy()
            pos += bias_len
            layers.append(TernaryLinear(in_dim, out_dim, w_ternary=w_t, scale=scale, bias=bias))
        return cls(layers)

    @classmethod
    def load_binary(cls, raw: bytes | memoryview) -> TernarySparseNet:
        mv = memoryview(raw)
        magic = bytes(mv[:8])
        if magic == MAGIC_SDT158_V2:
            return cls.load_binary_v2(mv)
        if magic != MAGIC_SDT158:
            raise ValueError("invalid SDT158 header magic")
        pos = 8
        (num_layers,) = struct.unpack_from("<H", mv, pos)
        pos += 2
        layers: list[TernaryLinear] = []
        for _ in range(num_layers):
            in_dim, out_dim, scale, packed_len = struct.unpack_from("<IIfI", mv, pos)
            pos += 16
            packed_slice = mv[pos : pos + packed_len]
            pos += packed_len
            bias_len = out_dim * 4
            bias = np.frombuffer(mv[pos : pos + bias_len], dtype="<f4").astype(np.float32).copy()
            pos += bias_len
            w_t = unpack_ternary_2bit(packed_slice, (out_dim, in_dim))
            layers.append(TernaryLinear(in_dim, out_dim, w_ternary=w_t, scale=scale, bias=bias))
        return cls(layers)


# ---------------------------------------------------------------------------
# 4. High-Dimensional 1,024–4,096-Bit Packed Binary Coordinate Store
# ---------------------------------------------------------------------------


def _tokenize_coord(text: str) -> list[str]:
    toks: list[str] = []
    buf: list[str] = []

    def _flush() -> None:
        if buf:
            toks.append("".join(buf).lower())
            buf.clear()

    for ch in text:
        o = ord(ch)
        if 0x4E00 <= o <= 0x9FFF or 0x3400 <= o <= 0x4DBF:
            _flush()
            toks.append(ch)
        elif ch.isalnum() or ch == "_":
            buf.append(ch)
        else:
            _flush()
    _flush()
    return toks


def encode_high_dim_coord(text: str, dim: int = 2048) -> bytes:
    """Encode arbitrary text/principle/code into a packed ``dim``-bit binary coordinate (128/256/512 B)."""
    if dim not in ALLOWED_COORD_DIMS:
        raise ValueError(f"dim must be one of {ALLOWED_COORD_DIMS}, got {dim}")
    n_bytes = dim // 8
    toks = _tokenize_coord(text or "")
    if not toks:
        return bytes(n_bytes)
    acc = np.zeros(dim, dtype=np.int32)
    chunks = (n_bytes + 63) // 64
    # Include unigrams + adjacent bigrams for higher compositional separability
    features = list(toks) + [f"{toks[i]}~{toks[i + 1]}" for i in range(len(toks) - 1)]
    for feat in features:
        raw_bytes = bytearray()
        fb = feat.encode("utf-8")
        for c in range(chunks):
            raw_bytes.extend(
                hashlib.blake2b(fb, digest_size=64, person=f"sd-hd-{c:02d}".encode("ascii")).digest()
            )
        bits = np.unpackbits(np.frombuffer(bytes(raw_bytes[:n_bytes]), dtype=np.uint8))
        acc += np.where(bits == 1, 1, -1)
    # Deterministic tie-break on even bits
    ties = np.arange(dim, dtype=np.int32) & 1
    out_bits = np.where(acc > 0, 1, np.where(acc < 0, 0, ties)).astype(np.uint8)
    return np.packbits(out_bits).tobytes()


@dataclass(frozen=True)
class CoordHit:
    key: str
    similarity: float
    payload: str
    category: str = ""


class HighDimCoordStore:
    """Vectorized 1,024 / 2,048 / 4,096-bit coordinate store using XOR + POPCNT."""

    def __init__(self, *, dim: int = 2048) -> None:
        if dim not in ALLOWED_COORD_DIMS:
            raise ValueError(f"dim must be one of {ALLOWED_COORD_DIMS}, got {dim}")
        self.dim = int(dim)
        self.n_bytes = self.dim // 8
        self._keys: list[str] = []
        self._payloads: list[str] = []
        self._categories: list[str] = []
        self._vecs: list[bytes] = []
        self._matrix: np.ndarray | None = None

    def __len__(self) -> int:
        return len(self._keys)

    @property
    def bytes_per_entry(self) -> int:
        return self.n_bytes

    def put(self, key: str, text: str, *, payload: str = "", category: str = "") -> bytes:
        vec = encode_high_dim_coord(text, dim=self.dim)
        self._keys.append(key)
        self._payloads.append(payload or text)
        self._categories.append(category)
        self._vecs.append(vec)
        self._matrix = None
        return vec

    def _ensure_matrix(self) -> np.ndarray:
        if self._matrix is None:
            if not self._vecs:
                self._matrix = np.zeros((0, self.n_bytes), dtype=np.uint8)
            else:
                self._matrix = np.frombuffer(b"".join(self._vecs), dtype=np.uint8).reshape(
                    len(self._vecs), self.n_bytes
                ).copy()
        return self._matrix

    def query(self, query_text: str, *, top_k: int = 5, category: str = "") -> list[CoordHit]:
        if not self._keys:
            return []
        q_vec = np.frombuffer(encode_high_dim_coord(query_text, dim=self.dim), dtype=np.uint8)
        mat = self._ensure_matrix()
        xor = np.bitwise_xor(mat, q_vec)
        dists = _POPCNT_LUT[xor].sum(axis=1).astype(np.float32)
        sims = np.maximum(0.0, 1.0 - 2.0 * dists / float(self.dim))
        order = np.argsort(-sims)
        hits: list[CoordHit] = []
        for idx in order:
            i = int(idx)
            if category and self._categories[i] != category:
                continue
            hits.append(
                CoordHit(
                    key=self._keys[i],
                    similarity=round(float(sims[i]), 4),
                    payload=self._payloads[i],
                    category=self._categories[i],
                )
            )
            if len(hits) >= max(1, int(top_k)):
                break
        return hits


# ---------------------------------------------------------------------------
# 5. Mode B: Fault-Tolerant Pipeline Parallelism across Owned Nodes
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ActivationPacket:
    """DID-signed 8-bit block-quantized activation tensor sent between pipeline stages."""

    stage_index: int
    layer_start: int
    layer_end: int
    node_id: str
    peer_did: str
    quantized_b64: str
    scale: float
    shape: tuple[int, ...]
    signature: str = ""

    def signing_body(self) -> dict:
        return {
            "stage_index": self.stage_index,
            "layer_start": self.layer_start,
            "layer_end": self.layer_end,
            "node_id": self.node_id,
            "peer_did": self.peer_did,
            "quantized_b64": self.quantized_b64,
            "scale": round(float(self.scale), 8),
            "shape": list(self.shape),
        }


@dataclass
class PipelineStageNode:
    """One owned device hosting a contiguous slice of layers ``[layer_start, layer_end)``."""

    node_id: str
    identity: Identity
    compute_weight: float = 1.0
    online: bool = True
    fail_once: bool = False
    _failed_already: bool = field(default=False, repr=False)
    layer_start: int = 0
    layer_end: int = 0

    @property
    def did(self) -> str:
        return self.identity.did

    def run_stage(
        self,
        net: TernarySparseNet,
        x: np.ndarray,
        *,
        stage_index: int,
        quantize_output: bool = True,
    ) -> tuple[np.ndarray, ActivationPacket]:
        if not self.online:
            raise ConnectionError(f"pipeline node {self.node_id} offline")
        if self.fail_once and not self._failed_already:
            self._failed_already = True
            self.online = False
            raise ConnectionError(f"pipeline node {self.node_id} dropped mid-forward")
        y = net.forward_range(x, self.layer_start, self.layer_end)
        if quantize_output:
            q, scale = quantize_int8_block(y)
            y_out = dequantize_int8_block(q, scale)
            q_b64 = base64.b64encode(q.tobytes()).decode("ascii")
        else:
            q, scale = quantize_int8_block(y)
            y_out = y
            q_b64 = base64.b64encode(q.tobytes()).decode("ascii")
        pkt = ActivationPacket(
            stage_index=stage_index,
            layer_start=self.layer_start,
            layer_end=self.layer_end,
            node_id=self.node_id,
            peer_did=self.did,
            quantized_b64=q_b64,
            scale=scale,
            shape=tuple(int(d) for d in y.shape),
        )
        env = sign_payload(self.identity, pkt.signing_body())
        signed_pkt = ActivationPacket(**{**pkt.__dict__, "signature": str(env["sig"])})
        return y_out, signed_pkt


@dataclass(frozen=True)
class PipelineRunReport:
    output: np.ndarray
    stages_executed: tuple[str, ...]
    rebalanced: bool
    dropped_nodes: tuple[str, ...]
    packets: tuple[ActivationPacket, ...]


class TernaryPipelineMesh:
    """Layer-split Mode B pipeline executor with Ed25519 DID verification & hot rebalancing."""

    def __init__(
        self,
        net: TernarySparseNet,
        hub_identity: Identity,
        nodes: Sequence[PipelineStageNode],
        *,
        allowlist: Allowlist | None = None,
    ) -> None:
        self.net = net
        self.hub_identity = hub_identity
        self._nodes: list[PipelineStageNode] = list(nodes)
        self._hub_fallback = PipelineStageNode("hub-local", hub_identity, compute_weight=1.0, online=True)
        if allowlist is not None:
            self.allowlist = allowlist
        else:
            self.allowlist = Allowlist({hub_identity.did, *(n.did for n in self._nodes)})
        self._active_stages: list[PipelineStageNode] = []
        self.assign_layers()

    @property
    def active_stages(self) -> tuple[PipelineStageNode, ...]:
        return tuple(self._active_stages)

    def assign_layers(self) -> list[tuple[str, int, int]]:
        """Partition ``net.num_layers`` contiguously across online owned nodes (or hub fallback)."""
        online = [n for n in self._nodes if n.online]
        if not online:
            online = [self._hub_fallback]
        n_layers = self.net.num_layers
        # Use at most n_layers nodes so every active stage owns >= 1 layer
        chosen = online[:n_layers]
        k = len(chosen)
        base, rem = divmod(n_layers, k)
        cursor = 0
        plan: list[tuple[str, int, int]] = []
        for idx, node in enumerate(chosen):
            count = base + (1 if idx < rem else 0)
            node.layer_start = cursor
            node.layer_end = cursor + count
            cursor += count
            plan.append((node.node_id, node.layer_start, node.layer_end))
        self._active_stages = chosen
        return plan

    def verify_packet(self, pkt: ActivationPacket) -> bool:
        if not pkt.signature or not self.allowlist.contains(pkt.peer_did):
            return False
        ok, signer = verify_payload(
            {**pkt.signing_body(), "signer": pkt.peer_did, "sig": pkt.signature},
            self.allowlist,
        )
        return ok and signer == pkt.peer_did

    def forward(self, x: np.ndarray, *, quantize_interstage: bool = True) -> PipelineRunReport:
        """Run end-to-end layer-split forward pass; hot-rebalance automatically on any node drop."""
        rebalanced = False
        dropped: list[str] = []

        for _attempt in range(len(self._nodes) + 2):
            cur = np.asarray(x, dtype=np.float32)
            packets: list[ActivationPacket] = []
            stages_run: list[str] = []
            failed = False
            n_stages = len(self._active_stages)
            for s_idx, stage in enumerate(self._active_stages):
                is_last = s_idx == n_stages - 1
                try:
                    cur, pkt = stage.run_stage(
                        self.net,
                        cur,
                        stage_index=s_idx,
                        quantize_output=quantize_interstage and not is_last,
                    )
                except ConnectionError:
                    stage.online = False
                    if stage.node_id not in dropped:
                        dropped.append(stage.node_id)
                    rebalanced = True
                    self.assign_layers()
                    failed = True
                    break
                if not self.verify_packet(pkt):
                    stage.online = False
                    if stage.node_id not in dropped:
                        dropped.append(stage.node_id)
                    rebalanced = True
                    self.assign_layers()
                    failed = True
                    break
                packets.append(pkt)
                stages_run.append(f"{stage.node_id}[{stage.layer_start}:{stage.layer_end}]")
            if not failed:
                return PipelineRunReport(
                    output=cur,
                    stages_executed=tuple(stages_run),
                    rebalanced=rebalanced,
                    dropped_nodes=tuple(dropped),
                    packets=tuple(packets),
                )
        raise RuntimeError("all pipeline nodes failed after rebalancing")


from .peer_layer import (  # noqa: E402
    KANERVA_ACTIVE_BITS,
    KANERVA_DIM,
    MAGIC_NVME_SLAB,
    MicroExpertWeights,
    PeerRouteDecision,
    PeerTernaryLayer,
    PowerInferExpertStore,
    SparseCoordHit,
    SparseKanervaCoordStore,
    decode_delta_varint,
    encode_delta_varint,
    encode_kanerva_sparse,
    sparse_intersection_count,
)

__all__ = [
    "ALLOWED_COORD_DIMS",
    "KANERVA_ACTIVE_BITS",
    "KANERVA_DIM",
    "MAGIC_NVME_SLAB",
    "MAGIC_SDT158",
    "MAGIC_SDT158_V2",
    "ActivationPacket",
    "CoordHit",
    "HighDimCoordStore",
    "MicroExpertWeights",
    "PeerRouteDecision",
    "PeerTernaryLayer",
    "PipelineRunReport",
    "PipelineStageNode",
    "PowerInferExpertStore",
    "SparseCoordHit",
    "SparseKanervaCoordStore",
    "TernaryLinear",
    "TernaryPipelineMesh",
    "TernarySparseNet",
    "compress_sdt158_v2_block",
    "decode_delta_varint",
    "decompress_sdt158_v2_block",
    "dequantize_int8_block",
    "encode_delta_varint",
    "encode_high_dim_coord",
    "encode_kanerva_sparse",
    "pack_ternary_2bit",
    "pack_ternary_5in1",
    "quantize_int8_block",
    "quantize_ternary_absmean",
    "sparse_intersection_count",
    "unpack_ternary_2bit",
    "unpack_ternary_5in1",
]
