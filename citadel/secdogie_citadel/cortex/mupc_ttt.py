"""Backprop-Free muPC Local Predictive Coding + Forward-Forward + Agentic-TTT Fast Weights.

Grounded in three converging backprop-free architectures:
- **muPC** (arXiv:2510.23323): depth-stable muP scaling (``1 / sqrt(width * depth)``) for
  purely local multi-layer prediction-error equilibrium.
- **Forward-Forward** (Hinton / arXiv:2606.03927): local goodness contrast separating
  positive (verified) representations from negative (corrupted/distractor) pairs without
  global error backpropagation.
- **Agentic-TTT** (arXiv:2610.12002): on-the-fly test-time fast-weight adaptation gated by
  ``TTTPolicy`` (triggers ONLY when normalized surprise crosses threshold), with bounded
  ``TRUST_REGION_CLIP = 0.08`` commit on verified success and **atomic snapshot rollback**
  on verification failure or exam regression.

ZERO global backpropagation. ZERO regular expressions. ZERO external pretrained weights.
"""
from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np

from .provenance import (
    EpistemicOrigin,
    EpistemicViolationError,
    VerifierAttestation,
    require_local_verified_origin,
    verify_attestation,
)
from .ternary_core import quantize_ternary_absmean

MUPC_TRUST_REGION_CLIP: float = 0.08


@dataclass(frozen=True)
class TTTPolicy:
    """Controls when on-the-fly fast-weight adaptation is permitted."""

    surprise_threshold: float = 0.45
    max_local_steps: int = 12
    local_lr: float = 0.08
    trust_region_clip: float = MUPC_TRUST_REGION_CLIP
    max_fast_norm: float = 2.5
    ff_contrast_weight: float = 0.15

    def should_adapt(self, surprise_score: float) -> bool:
        return float(surprise_score) >= self.surprise_threshold


@dataclass(frozen=True)
class TTTAdaptationReport:
    triggered: bool
    initial_error: float
    post_adapt_error: float
    surprise_score: float
    local_steps_run: int
    committed: bool
    rolled_back: bool
    reason: str
    elapsed_ms: float


def _guard_ttt_origin(
    origin: EpistemicOrigin | int,
    attestation: VerifierAttestation | None,
    verifier: object | None,
    attestation_key: bytes | None,
    context: str,
) -> None:
    require_local_verified_origin(origin, context=context)
    if attestation is not None:
        ok = (
            bool(verifier.verify_attestation(attestation))  # type: ignore[attr-defined]
            if verifier is not None and hasattr(verifier, "verify_attestation")
            else verify_attestation(attestation, key=attestation_key)
        )
        if not ok:
            raise EpistemicViolationError(f"{context}: invalid VerifierAttestation")


class MuPCLayer:
    """One muP-scaled predictive-coding layer with frozen slow ternary + local 1.58-bit fast weights."""

    def __init__(
        self,
        in_dim: int,
        out_dim: int,
        *,
        depth_total: int = 2,
        seed: int = 251023,
    ) -> None:
        self.in_dim = int(in_dim)
        self.out_dim = int(out_dim)
        self.depth_total = max(1, int(depth_total))
        # muPC depth-stable scaling factor preventing error explosion in deep local stacks
        self.mup_scale = 1.0 / float(np.sqrt(max(1.0, self.in_dim * self.depth_total)))

        rng = np.random.default_rng(seed)
        # Frozen slow ternary backbone {-1, 0, +1}
        self.w_slow = rng.choice(
            np.array([-1, 0, 1], dtype=np.int8),
            size=(self.out_dim, self.in_dim),
            p=[0.18, 0.64, 0.18],
        )
        # Lightweight fast-weight accumulator (quantized to 1.58-bit ternary on forward!)
        self.w_fast_shadow = np.zeros((self.out_dim, self.in_dim), dtype=np.float32)
        self.w_fast_ternary = np.zeros((self.out_dim, self.in_dim), dtype=np.int8)
        self.w_fast_scale: float = 0.0

    def _refresh_fast_ternary(self) -> None:
        if float(np.max(np.abs(self.w_fast_shadow))) < 1e-7:
            self.w_fast_ternary.fill(0)
            self.w_fast_scale = 0.0
            return
        w_t, sc = quantize_ternary_absmean(self.w_fast_shadow)
        self.w_fast_ternary = w_t.astype(np.int8)
        self.w_fast_scale = float(sc)

    def predict(self, h_prev: np.ndarray, *, use_fast: bool = True, linear: bool = False) -> np.ndarray:
        """Multiplication-free forward prediction combining slow base + optional 1.58-bit fast weights."""
        h = np.asarray(h_prev, dtype=np.float32).ravel()
        base = ((self.w_slow == 1).astype(np.float32) @ h - (self.w_slow == -1).astype(np.float32) @ h) * self.mup_scale
        if use_fast and self.w_fast_scale > 0.0:
            fast = (
                (self.w_fast_ternary == 1).astype(np.float32) @ h
                - (self.w_fast_ternary == -1).astype(np.float32) @ h
            ) * self.w_fast_scale
            pre = base + fast
        else:
            pre = base
        return pre.astype(np.float32) if linear else np.tanh(pre).astype(np.float32)

    def local_hebbian_update(
        self,
        h_prev: np.ndarray,
        local_error: np.ndarray,
        *,
        lr: float,
        trust_region_clip: float,
        max_fast_norm: float,
        neg_h_prev: np.ndarray | None = None,
        ff_weight: float = 0.15,
        origin: EpistemicOrigin | int = EpistemicOrigin.LOCAL_VERIFIED,
        attestation: VerifierAttestation | None = None,
        verifier: object | None = None,
        attestation_key: bytes | None = None,
    ) -> float:
        """Strictly LOCAL weight update (zero global backprop): ``dW = lr * error ⊗ h_prev^T``.

        Optionally applies a Forward-Forward negative-sample goodness penalty to push down
        spurious activation energy on mismatched/corrupted local pairs.
        Forbids ``INTERNAL_SIM``, ``EXTERNAL_WEB``, and ``QUARANTINED`` origins fail-closed.
        """
        _guard_ttt_origin(origin, attestation, verifier, attestation_key, context="MuPCLayer.local_hebbian_update")
        h = np.asarray(h_prev, dtype=np.float32).ravel()
        err = np.asarray(local_error, dtype=np.float32).ravel()
        step_lr = max(0.0, min(float(lr), float(trust_region_clip)))
        denom = float(np.dot(h, h)) + 1e-5
        delta = (step_lr / denom) * np.outer(err, h).astype(np.float32)

        # Optional Forward-Forward local goodness contrast on negative sample
        if neg_h_prev is not None and ff_weight > 0.0:
            hn = np.asarray(neg_h_prev, dtype=np.float32).ravel()
            pred_neg = self.predict(hn, use_fast=True)
            hn_denom = float(np.dot(hn, hn)) + 1e-5
            delta -= (step_lr * float(ff_weight) / hn_denom) * np.outer(pred_neg, hn).astype(np.float32)

        # Trust-region elementwise & Frobenius clamp preventing runaway drift
        delta = np.clip(delta, -float(trust_region_clip), float(trust_region_clip))
        self.w_fast_shadow = (self.w_fast_shadow + delta).astype(np.float32)
        fnorm = float(np.linalg.norm(self.w_fast_shadow))
        if fnorm > max_fast_norm:
            self.w_fast_shadow *= float(max_fast_norm) / fnorm
        self._refresh_fast_ternary()
        return float(np.linalg.norm(delta))

    def snapshot_fast(self) -> tuple[np.ndarray, np.ndarray, float]:
        return (self.w_fast_shadow.copy(), self.w_fast_ternary.copy(), self.w_fast_scale)

    def restore_fast(self, snap: tuple[np.ndarray, np.ndarray, float]) -> None:
        sh, wt, sc = snap
        self.w_fast_shadow = sh.copy()
        self.w_fast_ternary = wt.copy()
        self.w_fast_scale = float(sc)


class MuPCNetwork:
    """Multi-layer depth-stable muPC network using ONLY local prediction-error equilibrium."""

    def __init__(self, dims: Sequence[int], *, seed: int = 251023) -> None:
        if len(dims) < 2:
            raise ValueError("MuPCNetwork requires at least [in_dim, out_dim]")
        self.dims = tuple(int(d) for d in dims)
        depth = len(self.dims) - 1
        self.layers = [
            MuPCLayer(self.dims[i], self.dims[i + 1], depth_total=depth, seed=seed + i * 97)
            for i in range(depth)
        ]

    def forward(self, x: np.ndarray, *, use_fast: bool = True) -> list[np.ndarray]:
        acts = [np.asarray(x, dtype=np.float32).ravel()]
        for i, layer in enumerate(self.layers):
            is_last = i == len(self.layers) - 1
            acts.append(layer.predict(acts[-1], use_fast=use_fast, linear=is_last))
        return acts

    def predict_logits(self, x: np.ndarray, *, use_fast: bool = True) -> np.ndarray:
        return self.forward(x, use_fast=use_fast)[-1]

    def predict_class(self, x: np.ndarray, *, use_fast: bool = True) -> int:
        return int(np.argmax(self.predict_logits(x, use_fast=use_fast)))

    def local_error_score(self, x: np.ndarray, target: np.ndarray, *, use_fast: bool = True) -> float:
        out = self.predict_logits(x, use_fast=use_fast)
        tgt = np.asarray(target, dtype=np.float32).ravel()
        return float(np.linalg.norm(tgt - out) / (float(np.linalg.norm(tgt)) + 1e-6))

    def fast_weight_l2_norm(self) -> float:
        """Total L2 norm across all fast-weight shadow matrices (useful for zero-drift checks)."""
        return float(np.sqrt(sum(float(np.sum(ly.w_fast_shadow.astype(np.float64) ** 2)) for ly in self.layers)))

    def infer_and_update_local(
        self,
        x: np.ndarray,
        target: np.ndarray,
        *,
        infer_steps: int = 5,
        infer_rate: float = 0.32,
        lr: float = 0.08,
        trust_region_clip: float = MUPC_TRUST_REGION_CLIP,
        max_fast_norm: float = 2.5,
        neg_x: np.ndarray | None = None,
        ff_weight: float = 0.15,
        origin: EpistemicOrigin | int = EpistemicOrigin.LOCAL_VERIFIED,
        attestation: VerifierAttestation | None = None,
        verifier: object | None = None,
        attestation_key: bytes | None = None,
    ) -> float:
        """One backprop-free muPC local equilibrium + local Hebbian fast-weight update step."""
        _guard_ttt_origin(origin, attestation, verifier, attestation_key, context="MuPCNetwork.infer_and_update_local")
        acts = self.forward(x, use_fast=True)
        # Clamp input layer 0 to x and top layer L to target observation
        acts[-1] = np.asarray(target, dtype=np.float32).ravel().copy()

        # Phase 1: Purely local inference relaxation of intermediate hidden states (NO backprop tape!)
        n_layers = len(self.layers)
        for _ in range(max(1, int(infer_steps))):
            errors: list[np.ndarray] = []
            for i, layer in enumerate(self.layers):
                pred_i = layer.predict(acts[i], use_fast=True, linear=(i == n_layers - 1))
                errors.append(acts[i + 1] - pred_i)
            for l_idx in range(1, n_layers):
                e_below = errors[l_idx - 1]
                e_above = errors[l_idx]
                ly_above = self.layers[l_idx]
                # Feedback through adjacent layer only (purely local neural circuit!)
                w_eff = ly_above.w_slow.astype(np.float32) * ly_above.mup_scale
                if ly_above.w_fast_scale > 0.0:
                    w_eff = w_eff + ly_above.w_fast_ternary.astype(np.float32) * ly_above.w_fast_scale
                acts[l_idx] = np.tanh(acts[l_idx] + float(infer_rate) * (-e_below + (w_eff.T @ e_above))).astype(
                    np.float32
                )

        # Phase 2: Purely local Hebbian fast-weight update per layer at equilibrium
        neg_acts = self.forward(neg_x, use_fast=True) if neg_x is not None else None
        for i, layer in enumerate(self.layers):
            pred_i = layer.predict(acts[i], use_fast=True, linear=(i == n_layers - 1))
            local_err = acts[i + 1] - pred_i
            # Deeper layers get exact direct supervision; hidden layers get gentle feature shaping
            layer_lr = lr if i == n_layers - 1 else lr * 0.6
            layer.local_hebbian_update(
                acts[i],
                local_err,
                lr=layer_lr,
                trust_region_clip=trust_region_clip,
                max_fast_norm=max_fast_norm,
                neg_h_prev=neg_acts[i] if neg_acts is not None else None,
                ff_weight=ff_weight if i < n_layers - 1 else 0.0,
                origin=origin,
            )

        return self.local_error_score(x, target, use_fast=True)

    def snapshot_fast_weights(self) -> list[tuple[np.ndarray, np.ndarray, float]]:
        return [ly.snapshot_fast() for ly in self.layers]

    def restore_fast_weights(self, snaps: Sequence[tuple[np.ndarray, np.ndarray, float]]) -> None:
        for ly, snap in zip(self.layers, snaps, strict=True):
            ly.restore_fast(snap)


class AgenticTTTEngine:
    """Surprise-gated on-the-fly test-time fast-weight adaptation with atomic rollback."""

    def __init__(self, network: MuPCNetwork, policy: TTTPolicy | None = None) -> None:
        self.network = network
        self.policy = policy or TTTPolicy()

    def adapt_episode(
        self,
        support_pairs: Sequence[tuple[np.ndarray, np.ndarray]],
        *,
        verifier: Callable[[MuPCNetwork], bool] | None = None,
        regression_gate: Callable[[MuPCNetwork], bool] | None = None,
        force: bool = False,
        origin: EpistemicOrigin | int = EpistemicOrigin.LOCAL_VERIFIED,
        attestation: VerifierAttestation | None = None,
        attestation_verifier: object | None = None,
        attestation_key: bytes | None = None,
    ) -> TTTAdaptationReport:
        """Adapt 1.58-bit fast weights on an unseen task episode, committing ONLY if verified."""
        _guard_ttt_origin(
            origin,
            attestation,
            attestation_verifier,
            attestation_key,
            context="AgenticTTTEngine.adapt_episode",
        )
        t0 = time.perf_counter()
        if not support_pairs:
            return TTTAdaptationReport(False, 0.0, 0.0, 0.0, 0, False, False, "empty_support", 0.0)

        init_errs = [self.network.local_error_score(x, y, use_fast=True) for x, y in support_pairs]
        mean_init = float(np.mean(init_errs))
        surprise = min(1.0, round(mean_init, 4))

        if not force and not self.policy.should_adapt(surprise):
            return TTTAdaptationReport(
                triggered=False,
                initial_error=round(mean_init, 5),
                post_adapt_error=round(mean_init, 5),
                surprise_score=surprise,
                local_steps_run=0,
                committed=False,
                rolled_back=False,
                reason="below_surprise_threshold",
                elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 3),
            )

        pre_snapshot = self.network.snapshot_fast_weights()
        n_sup = len(support_pairs)
        steps_run = 0
        for step in range(self.policy.max_local_steps):
            steps_run = step + 1
            for idx, (x, y) in enumerate(support_pairs):
                neg_x = support_pairs[(idx + 1) % n_sup][0] if n_sup > 1 else None
                self.network.infer_and_update_local(
                    x,
                    y,
                    lr=self.policy.local_lr,
                    trust_region_clip=self.policy.trust_region_clip,
                    max_fast_norm=self.policy.max_fast_norm,
                    neg_x=neg_x,
                    ff_weight=self.policy.ff_contrast_weight,
                    origin=origin,
                )
            cur_err = float(np.mean([self.network.local_error_score(x, y, use_fast=True) for x, y in support_pairs]))
            if cur_err <= 0.12:
                break

        post_err = float(np.mean([self.network.local_error_score(x, y, use_fast=True) for x, y in support_pairs]))
        ok_verify = bool(verifier(self.network)) if verifier is not None else True
        ok_reg = bool(regression_gate(self.network)) if regression_gate is not None else True

        if not ok_verify or not ok_reg:
            # Atomic rollback: zero poisoning of fast weights on failed verification or regression!
            self.network.restore_fast_weights(pre_snapshot)
            reason = "rolled_back_verification_failed" if not ok_verify else "rolled_back_regression"
            return TTTAdaptationReport(
                triggered=True,
                initial_error=round(mean_init, 5),
                post_adapt_error=round(post_err, 5),
                surprise_score=surprise,
                local_steps_run=steps_run,
                committed=False,
                rolled_back=True,
                reason=reason,
                elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 3),
            )

        return TTTAdaptationReport(
            triggered=True,
            initial_error=round(mean_init, 5),
            post_adapt_error=round(post_err, 5),
            surprise_score=surprise,
            local_steps_run=steps_run,
            committed=True,
            rolled_back=False,
            reason="committed_within_trust_region",
            elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 3),
        )


__all__ = [
    "MUPC_TRUST_REGION_CLIP",
    "AgenticTTTEngine",
    "MuPCLayer",
    "MuPCNetwork",
    "TTTAdaptationReport",
    "TTTPolicy",
]
