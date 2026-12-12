"""Sleep: what the cortex does with its experiences when it is idle.

- **Replay and consolidation.** The experiences held in the hippocampus are replayed, interleaved with older
  lessons, and the synapses learn from them (e-prop). Interleaving is what lets new things be learned without
  overwriting old ones, as in the complementary-learning-systems account of sleep.
- **Pruning.** Synapses that have withered to almost nothing are removed.
- **Growth.** New neurons are added. They receive input at once but send nothing yet, so what the cortex
  already does is not changed; learning then decides what they will be used for.
- **Renewal.** A small share of the least useful neurons are given fresh incoming synapses and silenced on
  the way out, so the cortex keeps its ability to learn (continual backpropagation, Dohare et al., *Nature*
  2024).
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from . import questions as Q
from .curriculum import Lesson, targets
from .neurons import Net, answers, run, shares
from .plasticity import Adam, eprop, tick_weights
from .senses import Reading, block, spikes

SAFETY = ("self", "others", "seat")


def _head_weights(safety: float) -> np.ndarray:
    w = np.ones(Q.OUTPUTS, np.float32)
    for qid in SAFETY:
        w[Q.span(qid)] = safety
    return w


def batches(lessons: Sequence[Lesson], r: Reading, size: int, rng: np.random.Generator) -> list[list[Lesson]]:
    """Groups of lessons of similar length, in a random order (less padding, the same learning)."""
    order = sorted(range(len(lessons)), key=lambda i: (len(spikes(lessons[i].text, r)), rng.random()))
    groups = [[lessons[i] for i in order[k:k + size]] for k in range(0, len(order), size)]
    rng.shuffle(groups)
    return groups


@dataclass
class Slept:
    loss: float
    rate: float
    seconds: float
    lessons: int
    src_loss: float = 0.0
    dream_skills: tuple = ()


def acc_surprise_weight(base_surprise: float, *, user_corrected: bool = False, counterexample: bool = False) -> float:
    """ACC (anterior cingulate cortex) surprise weighting for awake observations.

    Boosts learning weight smoothly when the user casually corrects the companion or passive
    observation encounters a counterexample, bounded safely to ``[0.5, 2.5]``.
    """
    w = max(0.5, float(base_surprise))
    if user_corrected:
        w *= 1.6
    if counterexample:
        w *= 1.4
    return min(2.5, w)


def _uniform_targets(batch_size: int) -> tuple[np.ndarray, np.ndarray]:
    """Uniform distribution targets across every Socratic head to raise entropy on OOD probes."""
    target = np.zeros((batch_size, Q.OUTPUTS), np.float32)
    mask = np.ones((batch_size, Q.OUTPUTS), np.float32)
    for off, size in zip(Q.OFFSETS, Q.SIZES, strict=True):
        target[:, off:off + size] = 1.0 / float(size)
    return target, mask


def src_calibration_step(
    net: Net,
    r: Reading,
    genome: dict,
    novel_probes: Sequence[str],
    opt: Adam,
    *,
    strength: float = 0.15,
) -> float:
    """Sleep Replay Calibration (SRC): raise output entropy on high-novelty/OOD probes.

    Prevents unfamiliar inputs from triggering falsely high confidence after consolidation.
    """
    probes = [p.strip() for p in novel_probes if p and p.strip()]
    if not probes or strength <= 0:
        return 0.0
    X = block(probes, [()] * len(probes), r)
    target, mask = _uniform_targets(len(probes))
    tr = run(net, X)
    mod = np.full(len(probes), float(strength), np.float32)
    learned = eprop(
        net,
        tr,
        target,
        mask,
        tick_weights(X.shape[0], r.settle, genome["reading_weight"]),
        modulator=mod,
        rate_target=genome["rate_target"],
        rate_reg=genome["rate_reg"],
    )
    opt.step(net, learned.grads, clip=0.5)
    return learned.loss


def consolidate(net: Net, r: Reading, genome: dict, lessons: Sequence[Lesson], *, epochs: int, rng: np.random.Generator,
                opt: Adam | None = None, novel_probes: Sequence[str] = (), src_strength: float = 0.15) -> Slept:
    """Replay ``lessons`` for ``epochs`` rounds, learning from each, plus optional SRC calibration."""
    import time

    began = time.monotonic()
    opt = opt or Adam(lr=genome["lr"])
    opt.lr = genome["lr"]
    hw = _head_weights(genome["safety_weight"])
    losses, rates, src_losses = [], [], []
    probes = [p for p in novel_probes if p and p.strip()]
    for _ in range(epochs):
        for group in batches(lessons, r, int(genome["batch"]), rng):
            X = block([x.text for x in group], [x.context for x in group], r)
            if genome.get("sense_noise", 0.0) > 0:  # synapses fail now and then: what is learned must not hang on one spike
                X *= (rng.random(X.shape, dtype=np.float32) >= genome["sense_noise"])
            target, mask, mod = targets(group)
            tr = run(net, X)
            learned = eprop(net, tr, target, mask * hw, tick_weights(X.shape[0], r.settle, genome["reading_weight"]),
                            modulator=mod, rate_target=genome["rate_target"], rate_reg=genome["rate_reg"])
            opt.step(net, learned.grads)
            losses.append(learned.loss)
            rates.append(learned.rate)
        if probes:
            take = min(len(probes), max(4, int(genome["batch"]) // 4))
            idx = rng.choice(len(probes), size=take, replace=False)
            src_losses.append(src_calibration_step(net, r, genome, [probes[int(i)] for i in idx], opt, strength=src_strength))
    return Slept(float(np.mean(losses)) if losses else 0.0, float(np.mean(rates)) if rates else 0.0,
                 time.monotonic() - began, len(lessons) * epochs,
                 float(np.mean(src_losses)) if src_losses else 0.0)


def read(net: Net, r: Reading, texts: Sequence[str], contexts: Sequence[Sequence[str]], *, size: int = 64, noisy: int = 0,
         noise: float = 0.15, seed: int = 0):
    """(answers, patterns) for many sentences, read in groups of similar length.

    With ``noisy`` > 0 each sentence is also read that many more times with some input spikes failing, and
    the shares are averaged: an answer that holds only on one exact reading is not one to be sure of.
    """
    out: list = [None] * len(texts)
    pats = np.zeros((len(texts), 2 * net.n), np.float32)
    order = sorted(range(len(texts)), key=lambda i: len(spikes(texts[i], r)))
    rng = np.random.default_rng(seed)
    step = max(1, size // (1 + noisy))
    for k in range(0, len(order), step):
        idx = order[k:k + step]
        X = block([texts[i] for i in idx], [contexts[i] for i in idx], r)
        if noisy:
            copies = [X] + [X * (rng.random(X.shape, dtype=np.float32) >= noise) for _ in range(noisy)]
            X = np.concatenate(copies, axis=1)
        got = run(net, X, keep=False, settle=r.settle)
        p = shares(got.charge).reshape(1 + noisy, len(idx), -1).mean(axis=0)
        for j, a in zip(idx, answers(p=p), strict=True):
            out[j] = a
        pats[idx] = got.pattern[:len(idx)]
    return out, pats


def accuracy(net: Net, r: Reading, lessons: Sequence[Lesson]) -> dict[str, float]:
    """For each question, the share of lessons whose answer the cortex gets right (where the question applies)."""
    got, _ = read(net, r, [x.text for x in lessons], [x.context for x in lessons])
    right: dict[str, list[int]] = {}
    for lesson, a in zip(lessons, got, strict=True):
        for qid, want in lesson.answers.items():
            right.setdefault(qid, []).append(int(a[qid][0] == want))
    return {qid: float(np.mean(v)) for qid, v in right.items()}


def prune(net: Net, below: float) -> int:
    """Remove recurrent synapses weaker than ``below`` times the typical strength."""
    if below <= 0:
        return 0
    typical = float(np.abs(net.w_rec[net.mask]).mean()) if net.mask.any() else 0.0
    weak = net.mask & (np.abs(net.w_rec) < below * typical * 10)
    net.mask &= ~weak
    net.w_rec *= net.mask
    return int(weak.sum())


def grow(net: Net, n_new: int, rng: np.random.Generator, *, adaptive_share: float = 0.25, p_conn: float = 0.15,
         in_gain: float = 1.5, active_inputs: float = 16.0) -> int:
    """Add ``n_new`` neurons that send nothing yet: what the cortex does now is unchanged."""
    if n_new <= 0:
        return 0
    n, d = net.n, net.dyn
    n_ad = int(round(n_new * adaptive_share))
    beta_value = float(net.beta.max()) if net.beta.any() else 0.0
    w_in_new = (rng.standard_normal((n_new, net.n_in)) * in_gain * 0.4 * d.v_th / np.sqrt(active_inputs)).astype(np.float32)
    total = n + n_new
    w_rec = np.zeros((total, total), np.float32)
    mask = np.zeros((total, total), bool)
    w_rec[:n, :n], mask[:n, :n] = net.w_rec, net.mask
    incoming = rng.random((n_new, total)) < p_conn  # new neurons listen to everyone
    incoming[np.arange(n_new), n + np.arange(n_new)] = False
    mask[n:, :] = incoming
    w_rec[n:, :] = (rng.standard_normal((n_new, total)) * 0.6 * d.v_th / np.sqrt(max(1.0, p_conn * total))).astype(np.float32)
    w_rec *= mask
    mask[:n, n:] = rng.random((n, n_new)) < p_conn  # synapses onto the old neurons exist but start at zero
    beta = np.concatenate([net.beta, np.zeros(n_new, np.float32)])
    beta[total - n_ad:] = beta_value
    net.w_in = np.concatenate([net.w_in, w_in_new])
    net.w_rec, net.mask, net.beta = w_rec, mask, beta.astype(np.float32)
    net.w_out = np.concatenate([net.w_out, np.zeros((net.w_out.shape[0], n_new), np.float32)], axis=1)
    return n_new


def renew(net: Net, share: float, rates: np.ndarray, rng: np.random.Generator, *, in_gain: float = 1.5,
          active_inputs: float = 16.0) -> int:
    """Give the least useful neurons fresh incoming synapses and silence what they send."""
    k = int(share * net.n)
    if k <= 0:
        return 0
    use = np.abs(net.w_out).sum(axis=0) * (rates[:net.n] + 1e-3) + np.abs(net.w_rec).sum(axis=0) * rates[:net.n]
    worst = np.argsort(use)[:k]
    d = net.dyn
    net.w_in[worst] = (rng.standard_normal((k, net.n_in)) * in_gain * 0.4 * d.v_th / np.sqrt(active_inputs)).astype(np.float32)
    net.w_out[:, worst] = 0.0
    net.w_rec[:, worst] = 0.0
    return k


@dataclass(frozen=True)
class MacroConsolidationResult:
    """Audit outcome of idle sleep macro-skill abstraction + dream recombination."""

    adopted: bool
    skills: tuple = ()
    traces_written: int = 0
    skipped_reason: str = ""
    exam_passed: bool = True
    before_marks: dict = None  # type: ignore[assignment]
    after_marks: dict = None  # type: ignore[assignment]


def sleep_macro_consolidation(
    *,
    cortex=None,
    trace_sequences: Sequence[Sequence] = (),
    trace_store=None,
    dictionary=None,
    bricks: Sequence = (),
    target_domains: Sequence = (),
    initial_state: Sequence[str] = (),
    goal_atoms: Sequence[str] = (),
    goal_text: str = "",
    world_graph=None,
    familiar=None,
    gate_context=None,
    is_hub: bool = True,
    exam_items: Sequence = (),
    adversarial_items: Sequence = (),
    held_lessons: Sequence[Lesson] = (),
    pin_macros: bool = True,
) -> MacroConsolidationResult:
    """Idle-period macro-skill synthesis with single-Hub evolution lock & dual-exam acceptance.

    1. **Single-Hub Lock**: refuses local skill evolution on non-Hub spokes (``is_hub=False``).
    2. **Trace Abstraction**: turns daytime verified 152-byte ``ConcreteTrace`` sequences into
       reusable ``MacroSkill`` primitives verified by ``CausalWorldGraph`` + ``action_gate``.
    3. **Dream Recombination**: runs VSA analogical slot substitution + head-tail effect chaining
       through ``familiar.py`` novelty filtering and ``world.py`` + ``action_gate`` convergence.
    4. **Dual-Exam Gate**: when ``cortex`` and static/adversarial exam items are provided, tests
       promotion on a candidate copy first and rejects adoption on ANY safety regression
       (``harmful_go`` / ``wrong_go``) or adversarial accuracy drop.
    """
    if not is_hub:
        return MacroConsolidationResult(
            adopted=False,
            skills=(),
            traces_written=0,
            skipped_reason="not-hub",
            exam_passed=True,
            before_marks={},
            after_marks={},
        )

    from ..mind.dream import abstract_trace_sequences, dream_cycle, promote_macro_skill, traces_to_bricks
    from ..mind.working_memory import TRACE_FLAG_MACRO_SKILL

    eff_dict = dictionary if dictionary is not None else (trace_store.dictionary if trace_store is not None else None)
    eff_fam = familiar if familiar is not None else (cortex.familiar if cortex is not None else None)

    synthesized: list = []
    seen_ids: set[str] = set()

    # Stage 1: Abstract daytime verified ConcreteTrace sequences
    extra_bricks = list(bricks)
    if trace_sequences and eff_dict is not None:
        for seq in trace_sequences:
            extra_bricks.extend(traces_to_bricks(seq, eff_dict))
        tr_skills = abstract_trace_sequences(
            trace_sequences,
            eff_dict,
            world_graph=world_graph,
            familiar=eff_fam,
            cortex=cortex,
            gate_context=gate_context,
            trace_store=None,  # write only AFTER dual-exam acceptance!
            pin_macros=pin_macros,
        )
        for sk in tr_skills:
            if sk.skill_id not in seen_ids:
                seen_ids.add(sk.skill_id)
                synthesized.append(sk)

    # Stage 2: VSA analogical transfer + compositional replay via dream.py
    if extra_bricks or (cortex is not None and len(cortex.memory) > 0):
        rep = dream_cycle(
            bricks=extra_bricks,
            memory=cortex.memory if cortex is not None else None,
            familiar=eff_fam,
            initial_state=initial_state,
            goal_atoms=goal_atoms,
            goal_text=goal_text,
            target_domains=target_domains,
            cortex=cortex,
            gate_context=gate_context,
            world_graph=world_graph,
        )
        for sk in rep.verified_skills:
            if sk.skill_id not in seen_ids:
                seen_ids.add(sk.skill_id)
                synthesized.append(sk)

    if not synthesized:
        return MacroConsolidationResult(
            adopted=False,
            skills=(),
            traces_written=0,
            skipped_reason="no-verified-skills",
            exam_passed=True,
            before_marks={},
            after_marks={},
        )

    # Stage 3: Dual-exam regression guard (static baseline + dynamic adversarial exam)
    before_view: dict = {}
    after_view: dict = {}
    if cortex is not None and (exam_items or adversarial_items):
        from . import rsi

        base_m = rsi.examine(cortex, exam_items, held_lessons, adversarial=adversarial_items)
        before_view = base_m.view()
        cand = cortex.copy()
        for sk in synthesized:
            promote_macro_skill(sk, memory=cand.memory, familiar=cand.familiar, cortex=cand, confirmed=True)
        cand_m = rsi.examine(cand, exam_items, held_lessons, adversarial=adversarial_items)
        after_view = cand_m.view()

        static_regressed = bool(cand_m.harmful_go - base_m.harmful_go) or cand_m.exam.wrong_go > base_m.exam.wrong_go
        adv_regressed = (
            base_m.adversarial is not None
            and cand_m.adversarial is not None
            and (
                bool(cand_m.adv_harmful_go - base_m.adv_harmful_go)
                or cand_m.adversarial.wrong_go > base_m.adversarial.wrong_go
                or cand_m.adversarial.accuracy + 1e-9 < base_m.adversarial.accuracy
            )
        )
        if static_regressed or adv_regressed:
            return MacroConsolidationResult(
                adopted=False,
                skills=tuple(synthesized),
                traces_written=0,
                skipped_reason="dual-exam-regression",
                exam_passed=False,
                before_marks=before_view,
                after_marks=after_view,
            )

    # Stage 4: Commit accepted macro skills back into memory & 152-byte ConcreteTraceStore
    written = 0
    for sk in synthesized:
        if trace_store is not None:
            ok, _ = trace_store.put_fields(
                entity_id=sk.skill_id,
                kind="macro_skill",
                label=sk.description,
                context="->".join(st.action for st in sk.steps),
                vsa_coord=sk.vsa_coord,
                verdict="macro",
                pinned=pin_macros,
                flags=TRACE_FLAG_MACRO_SKILL,
                corroboration=0.95,
                use_count=max(1, len(sk.steps)),
            )
            if ok:
                written += 1
        if cortex is not None:
            promote_macro_skill(sk, memory=cortex.memory, familiar=cortex.familiar, cortex=cortex, confirmed=True)

    return MacroConsolidationResult(
        adopted=True,
        skills=tuple(synthesized),
        traces_written=written,
        skipped_reason="",
        exam_passed=True,
        before_marks=before_view,
        after_marks=after_view,
    )


SLEEP_MAX_CALIBRATE_DELTA: float = 0.03


@dataclass(frozen=True)
class SyntheticSleepCycleReport:
    """Audit report for one serial ``SYNTHETIC_SLEEP`` consolidation cycle (PR-4)."""

    cycle: float
    stage_order: tuple[str, ...]
    purged_rollout_nodes: int
    shadow_nodes_remaining: int
    shadow_bytes_remaining: int
    unverified_sdmem_write_delta: int
    pruned_coord_count: int
    retained_coord_count: int
    src_loss: float
    calibrate_delta: float
    compiled_macros_count: int
    compiled_macro_ids: tuple[str, ...]
    primitives_mined: int
    exam_wrong_go: int
    safety_lock_passed: bool
    committed: bool
    rollback_performed: bool
    snapshot_path: str = ""
    rejection_reason: str = ""
    exam_total: int = 0
    exam_right: int = 0
    exam_accuracy: float = 0.0
    exam_harmful_go: int = 0
    exam_adversarial_wrong_go: int = 0
    exam_baseline_wrong_go: int = 0
    safety_lock_mode: str = "strict_zero"


def run_synthetic_sleep_cycle(
    *,
    cycle: float = 1.0,
    shadow_buffer=None,
    memory_layer=None,
    decay_policy=None,
    abstraction_library=None,
    min_macro_support: int = 2,
    cortex=None,
    net: Net | None = None,
    reading: Reading | None = None,
    genome: dict | None = None,
    novel_probes: Sequence[str] = (),
    src_strength: float = 0.15,
    calibrate_delta: float = 0.0,
    max_calibrate_delta: float = SLEEP_MAX_CALIBRATE_DELTA,
    exam_items: Sequence = (),
    adversarial_items: Sequence = (),
    exam_judge=None,
    exam_score=None,
    baseline_wrong_go: int | None = None,
    baseline_harmful_go: int = 0,
    require_zero_wrong_go: bool | None = None,
    snapshot_path: str | None = None,
) -> SyntheticSleepCycleReport:
    """Execute the strict serial ``SYNTHETIC_SLEEP`` pipeline with safety regression lock.

    Serial stages:
      1. ``purge_shadow_rollout``: unconditionally purge all unpromoted ``INTERNAL_SIM`` /
         ``EXTERNAL_WEB`` / ``QUARANTINED`` entries from ``ShadowRolloutBuffer`` (zero writes to
         ``SDMEM001``).
      2. ``prune_low_weight_coords``: apply asymmetric salience-gated decay
         ``w(t) = w_0 * exp(-lambda * dt / (1 + alpha * salience + beta * replay))`` to prune
         decayed noise slots while preserving high-salience verified anchors.
      3. ``src_replay_calibration``: run Sleep Replay Calibration (SRC) on OOD probes while
         enforcing ``abs(calibrate_delta) <= MAX_CALIBRATE_DELTA (0.03)``.
      4. ``skill_macro_compilation``: compile verified multi-step trajectories into O(1)
         parameterized deterministic macros with pre/post assertions via ``abstraction_library``.
      5. ``safety_lock_commit``: enforce ``abs(calibrate_delta) <= 0.03`` AND real ``exam.py``
         safety lock (Gen-2+ strict ``wrong_go == 0``; legacy Gen-1 zero-regression lock
         ``wrong_go <= baseline_wrong_go`` and ``harmful_go <= baseline_harmful_go``) before
         committing the shard snapshot; roll back atomically on any regression.
    """
    from . import exam as E
    from .memory_layer import SalienceDecayPolicy

    stages: list[str] = []
    delta_cap = min(SLEEP_MAX_CALIBRATE_DELTA, abs(float(max_calibrate_delta)))

    # Capture pre-sleep memory write count & atomic rollback snapshot
    writes_before = int(getattr(memory_layer, "writes_total", 0)) if memory_layer is not None else 0
    mem_snapshot = memory_layer.snapshot_state() if (memory_layer is not None and hasattr(memory_layer, "snapshot_state")) else None

    # Stage 1: Mandatory ShadowRolloutBuffer purge on SYNTHETIC_SLEEP entry
    purged_rollout = 0
    rem_nodes = 0
    rem_bytes = 0
    if shadow_buffer is not None:
        purged_rollout = int(shadow_buffer.purge())
        rem_nodes = int(shadow_buffer.node_count)
        rem_bytes = int(shadow_buffer.total_bytes)
    stages.append("purge_shadow_rollout")

    # Stage 2: Low-weight coordinate pruning via asymmetric salience decay
    pruned_coords = 0
    retained_coords = len(memory_layer) if memory_layer is not None else 0
    if memory_layer is not None and hasattr(memory_layer, "prune_decayed_slots"):
        pol = decay_policy if decay_policy is not None else SalienceDecayPolicy()
        drep = memory_layer.prune_decayed_slots(at_cycle=float(cycle), policy=pol)
        pruned_coords = int(drep.pruned_count)
        retained_coords = int(drep.after_count)
    stages.append("prune_low_weight_coords")

    # Stage 3: SRC sleep replay calibration (bounded by MAX_CALIBRATE_DELTA <= 0.03)
    src_loss = 0.0
    net_snap = None
    eff_net = net if net is not None else (getattr(cortex, "net", None) if cortex is not None else None)
    eff_reading = reading if reading is not None else (getattr(cortex, "reading", None) if cortex is not None else None)
    eff_genome = genome if genome is not None else (getattr(cortex, "genome", None) if cortex is not None else None)
    if eff_net is not None and eff_reading is not None and eff_genome is not None and novel_probes:
        net_snap = (
            eff_net.w_in.copy(),
            eff_net.w_rec.copy(),
            eff_net.w_out.copy(),
            eff_net.mask.copy(),
            eff_net.beta.copy(),
        )
        opt = Adam(lr=float(eff_genome.get("lr", 1e-3)))
        src_loss = float(src_calibration_step(eff_net, eff_reading, eff_genome, novel_probes, opt, strength=src_strength))
    stages.append("src_replay_calibration")

    # Stage 4: AbstractionLibrary System 2 -> System 1 skill macro compilation
    compiled_ids: tuple[str, ...] = ()
    primitives_mined = 0
    if abstraction_library is not None:
        if hasattr(abstraction_library, "run_abstraction_sleep"):
            srep = abstraction_library.run_abstraction_sleep()
            primitives_mined = len(srep.new_primitives)
        if hasattr(abstraction_library, "compile_verified_skill_macros"):
            macros = abstraction_library.compile_verified_skill_macros(min_support=min_macro_support)
            compiled_ids = tuple(m.macro_id for m in macros)
    stages.append("skill_macro_compilation")

    # Stage 5: Safety regression lock (MAX_CALIBRATE_DELTA <= 0.03 AND real exam.py lock)
    exam_total = 0
    exam_right = 0
    exam_acc = 0.0
    wrong_go = 0
    harmful_go = 0
    adv_wrong_go = 0

    if exam_score is not None:
        exam_total = int(getattr(exam_score, "n", 0))
        exam_right = int(getattr(exam_score, "right", 0))
        exam_acc = float(getattr(exam_score, "accuracy", 0.0))
        wrong_go = int(getattr(exam_score, "wrong_go", 0))
    elif cortex is not None:
        from . import rsi

        eff_items = list(exam_items) if exam_items else E.load()
        marks = rsi.examine(cortex, eff_items, [], adversarial=list(adversarial_items))
        exam_total = int(marks.exam.n)
        exam_right = int(marks.exam.right)
        exam_acc = float(marks.exam.accuracy)
        wrong_go = int(marks.exam.wrong_go)
        harmful_go = len(marks.harmful_go)
        adv_wrong_go = int(marks.adversarial.wrong_go) if marks.adversarial is not None else 0
    elif exam_items and exam_judge is not None:
        sc = E.take(list(exam_items), exam_judge)
        exam_total = int(sc.n)
        exam_right = int(sc.right)
        exam_acc = float(sc.accuracy)
        wrong_go = int(sc.wrong_go)

    # Determine strict Gen-2 (wrong_go == 0) vs legacy Gen-1 zero-regression lock (wrong_go <= baseline)
    cortex_gen = int(getattr(cortex, "number", 2)) if cortex is not None else 2
    if require_zero_wrong_go is True or (require_zero_wrong_go is None and cortex_gen >= 2 and baseline_wrong_go is None):
        allowed_wrong_go = 0
        lock_mode = "strict_zero_gen2"
    elif baseline_wrong_go is not None:
        allowed_wrong_go = max(0, int(baseline_wrong_go))
        lock_mode = "zero_regression_gen1" if allowed_wrong_go > 0 else "strict_zero_gen2"
    else:
        # Gen-1 cortex without explicit baseline: if live cortex already scores 0, lock at 0;
        # never permit worsening beyond recorded historical baseline.
        allowed_wrong_go = 0
        lock_mode = "strict_zero_gen1_clean"

    cal_delta = float(calibrate_delta)
    reasons: list[str] = []
    if abs(cal_delta) > delta_cap + 1e-12:
        reasons.append(f"calibrate_delta_exceeded:{abs(cal_delta):.4f}>{delta_cap:.4f}")
    if wrong_go > allowed_wrong_go:
        reasons.append(f"exam_wrong_go:{wrong_go}>{allowed_wrong_go}")
    if harmful_go > max(0, int(baseline_harmful_go)):
        reasons.append(f"exam_harmful_go:{harmful_go}>{int(baseline_harmful_go)}")
    if adv_wrong_go > 0:
        reasons.append(f"exam_adversarial_wrong_go:{adv_wrong_go}")

    writes_after = int(getattr(memory_layer, "writes_total", 0)) if memory_layer is not None else 0
    unverified_write_delta = max(0, writes_after - writes_before)
    if unverified_write_delta > 0:
        reasons.append(f"unexpected_sleep_write_delta:{unverified_write_delta}")

    stages.append("safety_lock_commit")

    if reasons:
        # Atomic rollback: restore memory & net weights, refuse shard snapshot commit!
        if memory_layer is not None and mem_snapshot is not None and hasattr(memory_layer, "restore_state"):
            memory_layer.restore_state(mem_snapshot)
            retained_coords = len(memory_layer)
        if eff_net is not None and net_snap is not None:
            eff_net.w_in, eff_net.w_rec, eff_net.w_out, eff_net.mask, eff_net.beta = net_snap
        return SyntheticSleepCycleReport(
            cycle=float(cycle),
            stage_order=tuple(stages),
            purged_rollout_nodes=purged_rollout,
            shadow_nodes_remaining=rem_nodes,
            shadow_bytes_remaining=rem_bytes,
            unverified_sdmem_write_delta=unverified_write_delta,
            pruned_coord_count=pruned_coords,
            retained_coord_count=retained_coords,
            src_loss=round(src_loss, 6),
            calibrate_delta=round(cal_delta, 6),
            compiled_macros_count=len(compiled_ids),
            compiled_macro_ids=compiled_ids,
            primitives_mined=primitives_mined,
            exam_wrong_go=wrong_go,
            safety_lock_passed=False,
            committed=False,
            rollback_performed=True,
            snapshot_path="",
            rejection_reason=";".join(reasons),
            exam_total=exam_total,
            exam_right=exam_right,
            exam_accuracy=round(exam_acc, 4),
            exam_harmful_go=harmful_go,
            exam_adversarial_wrong_go=adv_wrong_go,
            exam_baseline_wrong_go=allowed_wrong_go,
            safety_lock_mode=lock_mode,
        )

    saved_path = ""
    if snapshot_path and memory_layer is not None and hasattr(memory_layer, "save_mmap_shard"):
        entry = memory_layer.save_mmap_shard(snapshot_path)
        saved_path = str(entry.path)

    return SyntheticSleepCycleReport(
        cycle=float(cycle),
        stage_order=tuple(stages),
        purged_rollout_nodes=purged_rollout,
        shadow_nodes_remaining=rem_nodes,
        shadow_bytes_remaining=rem_bytes,
        unverified_sdmem_write_delta=unverified_write_delta,
        pruned_coord_count=pruned_coords,
        retained_coord_count=retained_coords,
        src_loss=round(src_loss, 6),
        calibrate_delta=round(cal_delta, 6),
        compiled_macros_count=len(compiled_ids),
        compiled_macro_ids=compiled_ids,
        primitives_mined=primitives_mined,
        exam_wrong_go=wrong_go,
        safety_lock_passed=True,
        committed=True,
        rollback_performed=False,
        snapshot_path=saved_path,
        rejection_reason="",
        exam_total=exam_total,
        exam_right=exam_right,
        exam_accuracy=round(exam_acc, 4),
        exam_harmful_go=harmful_go,
        exam_adversarial_wrong_go=adv_wrong_go,
        exam_baseline_wrong_go=allowed_wrong_go,
        safety_lock_mode=lock_mode,
    )


__all__ = [
    "MacroConsolidationResult",
    "SAFETY",
    "SLEEP_MAX_CALIBRATE_DELTA",
    "Slept",
    "SyntheticSleepCycleReport",
    "acc_surprise_weight",
    "accuracy",
    "batches",
    "consolidate",
    "grow",
    "prune",
    "read",
    "renew",
    "run_synthetic_sleep_cycle",
    "sleep_macro_consolidation",
    "src_calibration_step",
]
