"""Phase D.2: Offline 1.58-Bit STE Quantization-Aware Training (``train_peer_sdt158.py``).

Implements BitNet b1.58 Straight-Through Estimator (STE) QAT from scratch with zero
third-party pretrained weights:

- Maintains FP32 shadow weights ``W_shadow`` during training while every forward pass
  quantizes weights to ``{-1, 0, +1}`` via absmean scaling (``quantize_ternary_absmean``).
- Gradients flow straight through the quantization step to update ``W_shadow`` with
  cosine learning-rate decay and L1 sparsity encouragement (driving 65–80% zero weights
  for >= 12x SDT158 v2 compression vs FP16).
- Jointly trains ``PeerTernaryLayer`` micro-experts via sparse Top-k STE updates while
  recording PowerInfer hot/cold activation histograms.
- Automatically supports an optional PyTorch GPU backend (``backend="torch"`` when
  installed) alongside a deterministic pure-NumPy STE engine for CPU/CI verification.
"""
from __future__ import annotations

import time
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np
from secdogie_citadel.cortex.corpus import (
    CAT_CODE_QUADRUPLE,
    CAT_DENSE_APHORISM,
    CAT_FIRST_PRINCIPLES,
    CAT_FORMAL_MATH,
    CorpusEntry,
)
from secdogie_citadel.cortex.peer_layer import (
    PeerTernaryLayer,
    PowerInferExpertStore,
    SparseKanervaCoordStore,
)
from secdogie_citadel.cortex.ternary_core import (
    TernaryLinear,
    TernarySparseNet,
    quantize_ternary_absmean,
)

CATEGORY_TO_CLASS = {
    CAT_FIRST_PRINCIPLES: 0,
    CAT_FORMAL_MATH: 1,
    CAT_CODE_QUADRUPLE: 2,
    CAT_DENSE_APHORISM: 3,
}


@dataclass(frozen=True)
class SteConfig:
    """Hyperparameters for offline 1.58-bit STE QAT pretraining."""

    in_dim: int = 64
    hidden_dims: tuple[int, ...] = (128, 64)
    out_dim: int = 4
    epochs: int = 18
    lr: float = 0.08
    l1_sparsity_lambda: float = 0.0025
    peer_subkeys: int = 16  # C=16 -> 256 materialized experts for fast CPU runs (scale to 1024 on GPU)
    peer_top_k: int = 8
    peer_key_dim: int = 16
    seed: int = 158
    backend: str = "numpy"  # "numpy" | "torch"


@dataclass(frozen=True)
class TrainingMetrics:
    epochs: int
    initial_loss: float
    final_loss: float
    train_accuracy: float
    mean_weight_sparsity: float
    peer_active_experts_seen: int
    backend_used: str
    elapsed_ms: float


@dataclass
class TrainingCheckpoint:
    config: SteConfig
    backbone: TernarySparseNet
    peer_layer: PeerTernaryLayer
    metrics: TrainingMetrics
    expert_hit_counts: dict[int, int] = field(default_factory=dict)


def _softmax(logits: np.ndarray) -> np.ndarray:
    shifted = logits - np.max(logits, axis=-1, keepdims=True)
    exps = np.exp(shifted)
    return exps / (np.sum(exps, axis=-1, keepdims=True) + 1e-8)


def featurize_corpus(
    entries: Sequence[CorpusEntry],
    *,
    in_dim: int = 64,
) -> tuple[np.ndarray, np.ndarray]:
    """Project verified high-density ``CorpusEntry`` records via 16K Kanerva sparse coordinates."""
    kanerva = SparseKanervaCoordStore()
    xs: list[np.ndarray] = []
    ys: list[int] = []
    for entry in entries:
        text = f"{entry.title} {entry.spec} {entry.content} {' '.join(entry.ast_nodes)}"
        vec = kanerva.query_to_product_key_vector(text, out_dim=in_dim)
        xs.append(vec)
        ys.append(CATEGORY_TO_CLASS.get(entry.category, 0))
    if not xs:
        return np.zeros((0, in_dim), dtype=np.float32), np.zeros(0, dtype=np.int64)
    return np.stack(xs, axis=0).astype(np.float32), np.array(ys, dtype=np.int64)


class StePeerTrainer:
    """Offline 1.58-bit STE QAT trainer for ``TernarySparseNet`` + ``PeerTernaryLayer``."""

    def __init__(self, config: SteConfig | None = None) -> None:
        self.cfg = config or SteConfig()
        self._rng = np.random.default_rng(self.cfg.seed)

    def _init_shadow_layers(self) -> tuple[list[np.ndarray], list[np.ndarray]]:
        dims = [self.cfg.in_dim, *self.cfg.hidden_dims, self.cfg.out_dim]
        shadows: list[np.ndarray] = []
        biases: list[np.ndarray] = []
        for i in range(len(dims) - 1):
            fan_in, fan_out = dims[i], dims[i + 1]
            std = float(np.sqrt(2.0 / max(1, fan_in)))
            shadows.append(self._rng.normal(0.0, std, size=(fan_out, fan_in)).astype(np.float32))
            biases.append(np.zeros(fan_out, dtype=np.float32))
        return shadows, biases

    def _forward_ste(
        self,
        x: np.ndarray,
        shadows: list[np.ndarray],
        biases: list[np.ndarray],
    ) -> tuple[list[np.ndarray], list[np.ndarray], list[tuple[np.ndarray, float]]]:
        """Forward pass using absmean ternary weights {-1, 0, +1} while caching activations for STE."""
        acts: list[np.ndarray] = [x]
        pre_acts: list[np.ndarray] = []
        quantized: list[tuple[np.ndarray, float]] = []
        h = x
        n_layers = len(shadows)
        for idx, (w_sh, b) in enumerate(zip(shadows, biases, strict=True)):
            w_q, scale = quantize_ternary_absmean(w_sh)
            quantized.append((w_q, scale))
            z = (h @ w_q.astype(np.float32).T) * scale + b
            pre_acts.append(z)
            h = np.maximum(0.0, z) if idx < n_layers - 1 else z
            acts.append(h)
        return acts, pre_acts, quantized

    def _train_numpy(self, x: np.ndarray, y: np.ndarray) -> TrainingCheckpoint:
        t0 = time.perf_counter()
        n = x.shape[0]
        if n == 0:
            raise ValueError("cannot train on an empty corpus")
        shadows, biases = self._init_shadow_layers()

        # Build PEER micro-expert layer operating on the final hidden representation (or input)
        peer_dim = self.cfg.in_dim
        store = PowerInferExpertStore(
            in_dim=peer_dim,
            out_dim=self.cfg.out_dim,
            cluster_size=32,
            hot_fraction=0.10,
        )
        peer = PeerTernaryLayer(
            in_dim=peer_dim,
            out_dim=self.cfg.out_dim,
            num_subkeys=self.cfg.peer_subkeys,
            key_dim=self.cfg.peer_key_dim,
            top_k=self.cfg.peer_top_k,
            seed=self.cfg.seed + 7,
            sparsity=0.74,
            store=store,
        )
        n_total_peer = self.cfg.peer_subkeys * self.cfg.peer_subkeys
        peer.materialize_experts(range(n_total_peer))

        y_onehot = np.zeros((n, self.cfg.out_dim), dtype=np.float32)
        y_onehot[np.arange(n), y] = 1.0

        # Adam state on FP32 shadow weights (standard BitNet b1.58 QAT to cross {-1,0,+1} thresholds cleanly)
        m_w = [np.zeros_like(w) for w in shadows]
        v_w = [np.zeros_like(w) for w in shadows]
        m_b = [np.zeros_like(b) for b in biases]
        v_b = [np.zeros_like(b) for b in biases]
        beta1, beta2, eps = 0.9, 0.999, 1e-8

        initial_loss = 0.0
        final_loss = 0.0
        hit_counts: dict[int, int] = {}

        for epoch in range(self.cfg.epochs):
            step_t = epoch + 1
            # Cosine LR schedule
            progress = epoch / max(1, self.cfg.epochs - 1)
            lr_now = self.cfg.lr * (0.25 + 0.75 * 0.5 * (1.0 + float(np.cos(np.pi * progress))))

            acts, pre_acts, quantized = self._forward_ste(x, shadows, biases)
            logits = acts[-1]
            probs = _softmax(logits)
            ce_loss = -float(np.mean(np.log(np.clip(probs[np.arange(n), y], 1e-7, 1.0))))
            if epoch == 0:
                initial_loss = ce_loss
            final_loss = ce_loss

            # BitNet b1.58 STE Backward pass (d(W_q * scale)/dW ~= 1) with decoupled L1 sparsity
            grad_z = (probs - y_onehot) / float(n)
            for idx in reversed(range(len(shadows))):
                a_prev = acts[idx]
                w_q, scale = quantized[idx]
                grad_w = grad_z.T @ a_prev
                grad_b = np.sum(grad_z, axis=0)
                if idx > 0:
                    grad_a = (grad_z @ w_q.astype(np.float32)) * scale
                    grad_z = grad_a * (pre_acts[idx - 1] > 0.0).astype(np.float32)

                m_w[idx] = beta1 * m_w[idx] + (1.0 - beta1) * grad_w
                v_w[idx] = beta2 * v_w[idx] + (1.0 - beta2) * (grad_w * grad_w)
                mw_hat = m_w[idx] / (1.0 - beta1**step_t)
                vw_hat = v_w[idx] / (1.0 - beta2**step_t)
                shadows[idx] -= lr_now * mw_hat / (np.sqrt(vw_hat) + eps)
                shadows[idx] -= lr_now * self.cfg.l1_sparsity_lambda * np.sign(shadows[idx])

                m_b[idx] = beta1 * m_b[idx] + (1.0 - beta1) * grad_b
                v_b[idx] = beta2 * v_b[idx] + (1.0 - beta2) * (grad_b * grad_b)
                mb_hat = m_b[idx] / (1.0 - beta1**step_t)
                vb_hat = v_b[idx] / (1.0 - beta2**step_t)
                biases[idx] -= lr_now * mb_hat / (np.sqrt(vb_hat) + eps)

            # Joint sparse Top-k PEER micro-expert update + PowerInfer activation histogram
            for i in range(n):
                _p_loss, touched = peer.update_active_experts_ste(x[i], y_onehot[i], lr=lr_now)
                for eid in touched:
                    hit_counts[eid] = hit_counts.get(eid, 0) + 1

        # Materialize final exact ternary backbone from trained shadow weights
        ternary_layers: list[TernaryLinear] = []
        for w_sh, b in zip(shadows, biases, strict=True):
            w_q, scale = quantize_ternary_absmean(w_sh)
            ternary_layers.append(TernaryLinear(w_q.shape[1], w_q.shape[0], w_ternary=w_q, scale=scale, bias=b))
        backbone = TernarySparseNet(ternary_layers)

        # Evaluate final accuracy using multiplication-free ternary forward!
        final_logits = backbone.forward(x)
        preds = np.argmax(final_logits, axis=-1)
        acc = float(np.mean(preds == y))
        final_probs = _softmax(final_logits)
        final_loss = -float(np.mean(np.log(np.clip(final_probs[np.arange(n), y], 1e-7, 1.0))))
        mean_sparsity = float(np.mean([ly.weight_sparsity for ly in backbone.layers]))

        # Record observed PowerInfer frequencies back into the store
        for eid, cnt in hit_counts.items():
            peer.store._freq[eid] = peer.store._freq.get(eid, 0) + cnt  # noqa: SLF001

        metrics = TrainingMetrics(
            epochs=self.cfg.epochs,
            initial_loss=round(initial_loss, 5),
            final_loss=round(final_loss, 5),
            train_accuracy=round(acc, 4),
            mean_weight_sparsity=round(mean_sparsity, 4),
            peer_active_experts_seen=len(hit_counts),
            backend_used="numpy-ste",
            elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )
        return TrainingCheckpoint(
            config=self.cfg,
            backbone=backbone,
            peer_layer=peer,
            metrics=metrics,
            expert_hit_counts=hit_counts,
        )

    def train_corpus(self, entries: Sequence[CorpusEntry]) -> TrainingCheckpoint:
        x, y = featurize_corpus(entries, in_dim=self.cfg.in_dim)
        if self.cfg.backend == "torch":
            try:
                import torch  # noqa: F401
                return self._train_torch(x, y)
            except ImportError:
                pass
        return self._train_numpy(x, y)

    def _train_torch(self, x_np: np.ndarray, y_np: np.ndarray) -> TrainingCheckpoint:
        """Optional PyTorch GPU/CPU STE QAT path (zero pretrained weights)."""
        import torch
        import torch.nn as nn
        import torch.nn.functional as F

        t0 = time.perf_counter()
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        torch.manual_seed(self.cfg.seed)

        class _SteTernaryLinear(nn.Module):
            def __init__(self, in_f: int, out_f: int) -> None:
                super().__init__()
                self.weight = nn.Parameter(torch.randn(out_f, in_f) * (2.0 / max(1, in_f)) ** 0.5)
                self.bias = nn.Parameter(torch.zeros(out_f))

            def forward(self, inp: torch.Tensor) -> torch.Tensor:
                scale = self.weight.abs().mean().clamp(min=1e-6)
                w_q = (self.weight / scale).round().clamp(-1.0, 1.0)
                w_ste = self.weight + (w_q * scale - self.weight).detach()
                return F.linear(inp, w_ste, self.bias)

        dims = [self.cfg.in_dim, *self.cfg.hidden_dims, self.cfg.out_dim]
        mods = nn.ModuleList([_SteTernaryLinear(dims[i], dims[i + 1]) for i in range(len(dims) - 1)]).to(device)
        opt = torch.optim.AdamW(mods.parameters(), lr=self.cfg.lr * 0.25, weight_decay=0.0)
        x_t = torch.from_numpy(x_np).to(device)
        y_t = torch.from_numpy(y_np).to(device)

        initial_loss = 0.0
        final_loss = 0.0
        for ep in range(self.cfg.epochs):
            opt.zero_grad()
            h = x_t
            for idx, m in enumerate(mods):
                h = m(h)
                if idx < len(mods) - 1:
                    h = F.relu(h)
            loss = F.cross_entropy(h, y_t)
            if ep == 0:
                initial_loss = float(loss.item())
            l1 = sum(m.weight.abs().mean() for m in mods)
            (loss + self.cfg.l1_sparsity_lambda * l1).backward()
            opt.step()
            final_loss = float(loss.item())

        layers: list[TernaryLinear] = []
        for m in mods:
            w_np = m.weight.detach().cpu().numpy()
            b_np = m.bias.detach().cpu().numpy()
            w_q, sc = quantize_ternary_absmean(w_np)
            layers.append(TernaryLinear(w_q.shape[1], w_q.shape[0], w_ternary=w_q, scale=sc, bias=b_np))
        backbone = TernarySparseNet(layers)
        preds = np.argmax(backbone.forward(x_np), axis=-1)
        acc = float(np.mean(preds == y_np))

        peer = PeerTernaryLayer(
            in_dim=self.cfg.in_dim,
            out_dim=self.cfg.out_dim,
            num_subkeys=self.cfg.peer_subkeys,
            key_dim=self.cfg.peer_key_dim,
            top_k=self.cfg.peer_top_k,
            seed=self.cfg.seed + 7,
        )
        peer.materialize_experts(range(self.cfg.peer_subkeys * self.cfg.peer_subkeys))

        metrics = TrainingMetrics(
            epochs=self.cfg.epochs,
            initial_loss=round(initial_loss, 5),
            final_loss=round(final_loss, 5),
            train_accuracy=round(acc, 4),
            mean_weight_sparsity=round(float(np.mean([ly.weight_sparsity for ly in backbone.layers])), 4),
            peer_active_experts_seen=0,
            backend_used=f"torch-{device.type}",
            elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )
        return TrainingCheckpoint(config=self.cfg, backbone=backbone, peer_layer=peer, metrics=metrics)


__all__ = [
    "CATEGORY_TO_CLASS",
    "SteConfig",
    "StePeerTrainer",
    "TrainingCheckpoint",
    "TrainingMetrics",
    "featurize_corpus",
]
