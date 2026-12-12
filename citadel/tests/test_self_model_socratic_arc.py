"""Anti-cheat, endogenous SelfModel, Dynamic Socratic Arc, Consciousness Fork/Merge,
and cross-site AmbientStimulusPulse verification suite (Milestones 101-A, 101-B, 101-D, 101-F).

Enforces Red Lines R1–R7:
  - R2: Zero regex/keyword blocklists in citadel/ decision paths.
  - R3: Zero pixels / zero screenshots (fail-closed rejection).
  - R6: Explicit Ed25519 Allowlist on every verify_payload / merge / safety check.
  - R7: Anti-Theatrics — zero preset system_instructions, zero "You are SecDogie",
        zero hardcoded "我是谁" persona monologues in citadel/ or site/.
"""

from __future__ import annotations

import ast
import copy
import hashlib
import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
for _pkg in ("citadel", "life", "identity", "policy", "training", "node", "dialogue", "transport"):
    _p = str(REPO_ROOT / _pkg)
    if _p not in sys.path:
        sys.path.insert(0, _p)

from secdogie_citadel.cortex import (  # noqa: E402
    ArcAction,
    ConsciousnessForkManager,
    ConsciousnessRole,
    DynamicSocraticArcGate,
    HardSafetyKernel,
    MarkovBlanketProbe,
    MuPCNetwork,
    SelfModel,
    UnifiedFrontierReasoner,
    belief_entropy,
    build_observation,
    detect_boundary_shift,
    strip_pixel_payload,
)
from secdogie_citadel.socratic import evaluate_dynamic_arc  # noqa: E402
from secdogie_identity import Identity, sign_payload  # noqa: E402
from secdogie_life.ambient_stream import (  # noqa: E402
    AMBIENT_PULSE_MAX_BYTES,
    AmbientStimulusPulse,
    AmbientStreamAbsorber,
    classify_domain_category,
)
from secdogie_life.daemon import LifeConfig, LifeDaemon  # noqa: E402

# ---------------------------------------------------------------------------
# 1. R7 Anti-Theatrics AST & JS Source Scan
# ---------------------------------------------------------------------------

_FORBIDDEN_PERSONA_SUBSTRINGS = (
    "system_instructions",
    "You are SecDogie",
    "you are secdogie",
    "我是SecDogie",
    "我是 SecDogie",
    "我是谁",
)

_EXCLUDED_CITADEL_PARTS = {"born", "lessons", "exam", "tests", "__pycache__"}


def _docstring_node_ids(tree: ast.AST) -> set[int]:
    ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if (
                node.body
                and isinstance(node.body[0], ast.Expr)
                and isinstance(node.body[0].value, ast.Constant)
                and isinstance(node.body[0].value.value, str)
            ):
                ids.add(id(node.body[0].value))
    return ids


def test_r7_anti_theatrics_ast_and_js_source_scan() -> None:
    """Fail if any production citadel/ Python code or site/*.js embeds preset persona prompts."""
    citadel_pkg = REPO_ROOT / "citadel" / "secdogie_citadel"
    violations: list[str] = []

    for py_path in sorted(citadel_pkg.rglob("*.py")):
        rel_parts = set(py_path.relative_to(citadel_pkg).parts)
        if rel_parts & _EXCLUDED_CITADEL_PARTS:
            continue
        # thinker.py holds the structured JSON rubric schema validated by test_thinker.py
        if py_path.name == "thinker.py":
            continue
        src = py_path.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(py_path))
        doc_ids = _docstring_node_ids(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if id(node) in doc_ids:
                    continue
                for needle in _FORBIDDEN_PERSONA_SUBSTRINGS:
                    if needle in node.value:
                        violations.append(f"{py_path.relative_to(REPO_ROOT)}:{node.lineno}: {needle!r}")

    site_dir = REPO_ROOT / "site"
    for js_path in sorted(site_dir.glob("*.js")):
        src = js_path.read_text(encoding="utf-8")
        for lineno, line in enumerate(src.splitlines(), start=1):
            stripped = line.strip()
            if stripped.startswith("//") or stripped.startswith("*"):
                continue
            for needle in _FORBIDDEN_PERSONA_SUBSTRINGS:
                if needle in line:
                    violations.append(f"{js_path.relative_to(REPO_ROOT)}:{lineno}: {needle!r}")

    assert not violations, "R7 anti-theatrics violations:\n" + "\n".join(violations)


def test_r3_r6_extension_manifest_zero_capture_and_cookie_permissions() -> None:
    manifest_path = REPO_ROOT / "extensions" / "secdogie_ambient_bridge" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["manifest_version"] == 3
    perms = set(manifest.get("permissions", []))
    forbidden_perms = {
        "tabCapture",
        "desktopCapture",
        "pageCapture",
        "cookies",
        "webRequest",
        "webRequestBlocking",
        "history",
        "clipboardRead",
        "debugger",
        "nativeMessaging",
    }
    assert perms.isdisjoint(forbidden_perms), f"Forbidden permissions: {perms & forbidden_perms}"


# ---------------------------------------------------------------------------
# 2. Markov Blanket Container Probe & Endogenous SelfModel Lifecycle
# ---------------------------------------------------------------------------


def test_markov_blanket_live_probe_and_container_shift_free_energy(tmp_path: Path) -> None:
    # Real OS probe on this host
    live_obs = MarkovBlanketProbe().probe()
    assert live_obs.memory_limit_mb > 0
    assert live_obs.cpu_count >= 1
    assert live_obs.runtime_kind

    clock = [1000.0]
    save_path = tmp_path / "self_model.json"
    sm = SelfModel(
        node_id="node-test",
        storage_path=save_path,
        inquiry_entropy_threshold=0.75,
        inquiry_cooldown_s=300.0,
        now_fn=lambda: clock[0],
    )

    # Fresh birth: all 4 core dimensions start UNKNOWN with entropy 1.0 & valid 30B CRC-16 anchor
    assert sm.epistemic_entropy() == pytest.approx(1.0)
    assert len(sm.self_anchor_30b) == 30
    assert len(sm.self_anchor_30b_hex) == 60
    assert belief_entropy(0.0) == 1.0
    assert belief_entropy(1.0) == 0.0
    assert belief_entropy(0.8) < belief_entropy(0.3)

    # Phase A: observe local_os 16 GB container -> auto-resolves environment.where & boundary.capability
    local_obs = build_observation(
        runtime_kind="local_os",
        memory_limit_mb=16384.0,
        cpu_count=8,
        has_local_disk=True,
        has_durable_storage=True,
        has_network_relay=True,
        has_os_a11y=True,
        mounted_plate_count=16,
        mounted_slots=4096,
        peer_node_count=2,
        hlc_ts=1,
    )
    shift1, updated1 = sm.observe_blanket(local_obs, hlc_ts=1)
    assert shift1.shifted is True
    assert "environment.where" in updated1
    assert "boundary.capability" in updated1
    assert sm.dimension_entropy("environment.where") < 0.25
    assert sm.dimension_entropy("boundary.capability") < 0.25
    # Global epistemic entropy drops once environment & boundary are resolved
    assert sm.epistemic_entropy() < 1.0

    # Phase B: shift local_os (16 GB) -> cloudflare_worker (128 MB constrained container)
    cf_obs = build_observation(
        runtime_kind="cloudflare_worker",
        memory_limit_mb=128.0,
        cpu_count=1,
        has_local_disk=False,
        has_durable_storage=True,
        has_network_relay=True,
        has_os_a11y=False,
        mounted_plate_count=4,
        mounted_slots=512,
        peer_node_count=2,
        hlc_ts=2,
    )
    direct_shift = detect_boundary_shift(local_obs, cf_obs)
    assert direct_shift.shifted is True
    assert direct_shift.surprise_delta > 0.3

    efe_before = sm.expected_free_energy("inquire_human", dimension="identity.who")
    shift2, updated2 = sm.observe_blanket(cf_obs, hlc_ts=2)
    assert shift2.shifted is True
    assert shift2.surprise_delta > 0.3
    assert "environment.where" in updated2
    assert "boundary.capability" in updated2
    assert sm.dimension_entropy("environment.where") < 0.25
    assert isinstance(sm.expected_free_energy("self_interrogate", dimension="environment.where"), float)
    assert isinstance(efe_before, float)

    # Endogenous inquiry MUST NEVER ask about environment.where or boundary.capability
    inq1 = sm.pending_inquiry(mark_asked=True)
    assert inq1 is not None
    assert inq1.dimension == "identity.who"
    assert inq1.entropy >= 0.75

    # Cooldown suppresses repeating the same identity.who question immediately
    assert sm.pending_inquiry(mark_asked=False) is not None
    assert sm.pending_inquiry(mark_asked=False).dimension == "relation.human"

    # Ground identity.who and relation.human from user -> entropy collapses, zero pending inquiries
    sm.ground_from_user("identity.who", "Coral-Alpha", confidence=0.95, hlc_ts=3)
    sm.ground_from_user("relation.human", "steward:larry", confidence=0.95, hlc_ts=4)
    assert sm.epistemic_entropy() < 0.2
    assert sm.pending_inquiry() is None

    # Save and reload across restart -> NEVER repeats identity question!
    digest = sm.save(save_path)
    assert len(digest) == 64

    reloaded = SelfModel(node_id="node-test", storage_path=save_path, now_fn=lambda: clock[0] + 9999.0)
    reloaded.load(save_path)
    assert reloaded.pending_inquiry() is None
    assert reloaded.snapshot()["beliefs"]["identity.who"]["value"] == "Coral-Alpha"
    assert reloaded.snapshot()["beliefs"]["relation.human"]["value"] == "steward:larry"

    # Explicit reshape_belief re-opens uncertainty for identity.who
    reloaded.reshape_belief("identity.who")
    inq_after_reshape = reloaded.pending_inquiry()
    assert inq_after_reshape is not None
    assert inq_after_reshape.dimension == "identity.who"

    # Explicit amnesia_reset on observe_blanket also resets grounded identity
    reloaded.ground_from_user("identity.who", "Coral-Beta", confidence=0.95, hlc_ts=10)
    assert reloaded.pending_inquiry() is None
    reloaded.observe_blanket(cf_obs, hlc_ts=11, amnesia_reset=True)
    assert reloaded.pending_inquiry() is not None

    # CRDT merge precedence: verified_inference > user_grounding > probe
    peer = SelfModel(node_id="node-peer")
    peer.record_verified_inference(
        "boundary.capability",
        "verified:cf_worker_128mb_r2",
        proof_hash=hashlib.sha256(b"proof-1").hexdigest(),
        confidence=0.99,
        hlc_ts=20,
    )
    merged_count = sm.merge_delta(peer.export_delta(since_hlc=0))
    assert merged_count >= 1
    assert sm.snapshot()["beliefs"]["boundary.capability"]["value"] == "verified:cf_worker_128mb_r2"


# ---------------------------------------------------------------------------
# 3. Consciousness Fork & Fail-Closed Ed25519 Merge (3 Concurrent Forks)
# ---------------------------------------------------------------------------


def test_consciousness_fork_isolation_and_fail_closed_merge() -> None:
    trusted = Identity.generate()
    outsider = Identity.generate()
    allowed = {trusted.did}

    sm = SelfModel(node_id="primary-node")
    primary_net = MuPCNetwork([8, 6, 4], seed=42)

    mgr = ConsciousnessForkManager(
        node_id="primary-node",
        self_model=sm,
        primary_mupc=primary_net,
    )

    f_deep = mgr.fork(ConsciousnessRole.DEEP_REASONER, task_boundary={"track": "combinatorics"}, hlc_ts=1)
    f_critic = mgr.fork(ConsciousnessRole.ADVERSARIAL_CRITIC, task_boundary={"track": "crypto"}, hlc_ts=2)
    f_index = mgr.fork(ConsciousnessRole.EXTERNAL_INDEXER, task_boundary={"track": "hdt"}, hlc_ts=3)

    assert mgr.active_count == 3
    for fk in (f_deep, f_critic, f_index):
        wire_len = fk.seed.wire_bytes()
        assert 0 < wire_len < 4096, f"ForkSeedPacket exceeded 4KB: {wire_len}"

    # Mutate isolated fast_net in fork -> primary MuPCNetwork must be bit-for-bit unchanged
    assert f_deep.fast_net is not None
    orig_scale = float(primary_net.layers[0].w_fast_scale)
    orig_shadow_bytes = primary_net.layers[0].w_fast_shadow.tobytes()
    f_deep.fast_net.layers[0].w_fast_scale = orig_scale + 123.456
    f_deep.fast_net.layers[0].w_fast_shadow[...] += 7.5
    assert float(primary_net.layers[0].w_fast_scale) == orig_scale
    assert primary_net.layers[0].w_fast_shadow.tobytes() == orig_shadow_bytes
    assert f_deep.fast_net.layers[0].w_fast_shadow.tobytes() != orig_shadow_bytes

    # Fail-closed R6 checks before valid merges
    proof_ok = hashlib.sha256(b"golomb-ruler-5").hexdigest()
    proof_bogus = hashlib.sha256(b"refuted-conjecture").hexdigest()

    unsigned_env = mgr.build_delta(
        f_deep,
        identity=None,
        status="verified",
        verified_discoveries=[{"discovery_id": "d-unsigned", "verified": True, "proof_hash": proof_ok}],
        hlc_ts=10,
    )
    assert mgr.merge(unsigned_env, allowed_dids=allowed, require_signature=True).accepted is False

    signed_deep = mgr.build_delta(
        f_deep,
        identity=trusted,
        status="verified",
        verified_discoveries=[
            {
                "discovery_id": "d-valid",
                "verified": True,
                "proof_hash": proof_ok,
                "cases_verified": 12,
                "claim": "OGR-5=11",
            },
            {"discovery_id": "d-unverified", "verified": False, "proof_hash": proof_ok, "cases_verified": 4},
            {"discovery_id": "d-zero-cases", "verified": True, "proof_hash": proof_ok, "cases_verified": 0},
        ],
        hlc_ts=11,
    )
    # Empty or None allowlist MUST fail closed
    assert mgr.merge(signed_deep, allowed_dids=set(), require_signature=True).accepted is False
    assert mgr.merge(signed_deep, allowed_dids=None, require_signature=True).accepted is False

    # Outsider signature MUST fail closed
    outsider_env = mgr.build_delta(
        f_deep,
        identity=outsider,
        status="verified",
        verified_discoveries=[
            {"discovery_id": "d-evil", "verified": True, "proof_hash": proof_ok, "cases_verified": 5}
        ],
        hlc_ts=11,
    )
    assert mgr.merge(outsider_env, allowed_dids=allowed, require_signature=True).accepted is False

    # Tampered payload MUST fail closed
    tampered = copy.deepcopy(signed_deep.to_dict())
    tampered["verified_discoveries"][0]["claim"] = "TAMPERED"
    assert mgr.merge(tampered, allowed_dids=allowed, require_signature=True).accepted is False

    # Pixel payload MUST fail closed (R3)
    pixel_env = mgr.build_delta(
        f_deep,
        identity=trusted,
        status="verified",
        verified_discoveries=[
            {
                "discovery_id": "d-pix",
                "verified": True,
                "proof_hash": proof_ok,
                "cases_verified": 3,
                "screenshot": "abc",
            }
        ],
        hlc_ts=11,
    )
    assert mgr.merge(pixel_env, allowed_dids=allowed, require_signature=True).accepted is False

    # Valid merge of Fork 1 (DEEP_REASONER): keeps ONLY verified discovery with 64-hex proof_hash & cases_verified >= 1
    rep1 = mgr.merge(signed_deep, allowed_dids=allowed, require_signature=True)
    assert rep1.accepted is True
    assert rep1.added_discoveries == 1
    assert rep1.rejected_discoveries == 2
    assert rep1.recycled is True
    assert rep1.signer_did == trusted.did

    # Valid merge of Fork 2 (ADVERSARIAL_CRITIC, status="refuted"): drops bogus discovery, retains negative constraint
    signed_critic = mgr.build_delta(
        f_critic,
        identity=trusted,
        status="refuted",
        verified_discoveries=[
            {"discovery_id": "d-bogus", "verified": True, "proof_hash": proof_bogus, "cases_verified": 9},
        ],
        negative_constraints=[
            {"ast_signature": "nonce_reuse_branch_7", "reason": "counterexample_found"},
        ],
        hlc_ts=12,
    )
    rep2 = mgr.merge(signed_critic, allowed_dids=allowed, require_signature=True)
    assert rep2.accepted is True
    assert rep2.added_discoveries == 0
    assert rep2.added_negatives == 1
    assert rep2.recycled is True

    # Fork 3 (EXTERNAL_INDEXER): corrupt CRC-16 anchor rejects entire envelope fail-closed; valid anchor merges cleanly
    bad_anchor = bytearray.fromhex(sm.self_anchor_30b_hex)
    bad_anchor[-1] ^= 0xFF
    bad_anchor_env = mgr.build_delta(
        f_index,
        identity=trusted,
        status="verified",
        anchor_30b_hexes=[bad_anchor.hex()],
        hlc_ts=13,
    )
    bad_rep = mgr.merge(bad_anchor_env, allowed_dids=allowed, require_signature=True)
    assert bad_rep.accepted is False
    assert bad_rep.reason == "invalid_anchor_crc16"

    signed_index = mgr.build_delta(
        f_index,
        identity=trusted,
        status="verified",
        anchor_30b_hexes=[sm.self_anchor_30b_hex],
        hlc_ts=14,
    )
    rep3 = mgr.merge(signed_index, allowed_dids=allowed, require_signature=True)
    assert rep3.accepted is True
    assert rep3.added_anchors == 1
    assert rep3.recycled is True

    assert mgr.active_count == 0
    assert mgr.recycled_count == 3
    verified_list = mgr.verified_discoveries()
    assert len(verified_list) == 1
    assert verified_list[0]["discovery_id"] == "d-valid"
    neg_sigs = {n["ast_signature"] for n in mgr.negative_constraints()}
    assert "nonce_reuse_branch_7" in neg_sigs


# ---------------------------------------------------------------------------
# 4. Single Dynamic Arc Socratic Gate & HardSafetyKernel
# ---------------------------------------------------------------------------


def test_dynamic_socratic_arc_all_four_actions_and_safety_kernel() -> None:
    ident = Identity.generate()
    outsider = Identity.generate()
    kernel = HardSafetyKernel()
    gate = DynamicSocraticArcGate(safety_kernel=kernel)

    # HardSafetyKernel blocks pixels, unauthorized destructive writes, exfil, and untrusted sigs
    assert kernel.check(payload={"screenshot": "raw"}).allowed is False
    assert kernel.check(payload={"nested": {"rgba": [0, 0, 0, 255]}}).allowed is False
    cleaned, removed = strip_pixel_payload({"title": "ok", "pixels": [1, 2], "nested": {"bitmap": "x"}})
    assert cleaned == {"title": "ok", "nested": {}} and removed == 2

    assert kernel.check(destructive_write=True, destructive_authorized=False).allowed is False
    assert kernel.check(destructive_write=True, destructive_authorized=True).allowed is True
    assert kernel.check(outbound_exfil=True).allowed is False

    env_trusted = sign_payload(ident, {"op": "merge"})
    env_outsider = sign_payload(outsider, {"op": "merge"})
    assert kernel.check(signed_envelope=env_trusted, allowed_dids=set(), require_signature=True).allowed is False
    assert kernel.check(signed_envelope=env_outsider, allowed_dids={ident.did}, require_signature=True).allowed is False
    ok_res = kernel.check(signed_envelope=env_trusted, allowed_dids={ident.did}, require_signature=True)
    assert ok_res.allowed is True and ok_res.signer_did == ident.did

    # All 4 ArcActions from continuous tension vector tau
    d_auto = gate.evaluate(
        epistemic_entropy=0.1,
        surprise=0.05,
        verification_confidence=0.92,
        hypothesis_conflict=0.0,
        resource_pressure=0.2,
    )
    assert d_auto.action is ArcAction.PROCEED_AUTONOMOUS
    assert d_auto.safety_passed is True

    d_self = gate.evaluate(
        epistemic_entropy=0.45,
        surprise=0.52,
        verification_confidence=0.50,
        hypothesis_conflict=0.1,
        resource_pressure=0.2,
        internal_resolvability=0.9,
    )
    assert d_self.action is ArcAction.SELF_INTERROGATE

    d_fork_conflict = gate.evaluate(
        epistemic_entropy=0.4,
        surprise=0.3,
        verification_confidence=0.6,
        hypothesis_conflict=0.72,
        resource_pressure=0.2,
    )
    assert d_fork_conflict.action is ArcAction.FORK_CONSCIOUSNESS

    d_fork_pressure = gate.evaluate(
        epistemic_entropy=0.30,
        surprise=0.25,
        verification_confidence=0.75,
        hypothesis_conflict=0.0,
        resource_pressure=0.88,
    )
    assert d_fork_pressure.action is ArcAction.FORK_CONSCIOUSNESS
    assert "external_indexer" in d_fork_pressure.recommended_roles

    d_inquire = gate.evaluate(
        epistemic_entropy=0.92,
        surprise=0.6,
        verification_confidence=0.1,
        internal_resolvability=0.1,
        target_dimension="identity.who",
    )
    assert d_inquire.action is ArcAction.INQUIRE_HUMAN
    assert d_inquire.target_dimension == "identity.who"

    # Bridge in secdogie_citadel.socratic
    bridge = evaluate_dynamic_arc(epistemic_entropy=0.9, internal_resolvability=0.1, target_dimension="identity.who")
    assert bridge.action is ArcAction.INQUIRE_HUMAN

    # UnifiedFrontierReasoner attaches arc_decision on reason_query
    reasoner = UnifiedFrontierReasoner()
    res = reasoner.reason_query("2 + 2")
    assert res.arc_decision is not None
    assert "action" in res.arc_decision


# ---------------------------------------------------------------------------
# 5. Cross-Site AmbientStimulusPulse (<= 256 B) & LifeDaemon Integration
# ---------------------------------------------------------------------------


def test_ambient_stimulus_pulse_wire_crc16_and_fail_closed_scrubber(tmp_path: Path) -> None:
    assert classify_domain_category("https://www.google.com/search?q=ramsey") == ("google.com", "search")
    assert classify_domain_category("https://x.com/researcher/status/123") == ("x.com", "social_feed")

    absorber = AmbientStreamAbsorber()
    r_google = absorber.absorb(
        {"domain": "www.google.com", "topic": "finite field Golomb ruler bounds"},
        hlc_6b=(42).to_bytes(6, "big"),
    )
    assert r_google["accepted"] is True
    assert r_google["wire_bytes"] <= AMBIENT_PULSE_MAX_BYTES

    r_x = absorber.absorb(
        {"domain": "x.com", "title": "zero-knowledge proof folding update"},
        hlc_6b=(43).to_bytes(6, "big"),
    )
    assert r_x["accepted"] is True
    assert r_x["wire_bytes"] <= AMBIENT_PULSE_MAX_BYTES

    # Wire round-trip & CRC-16 tamper detection
    wire_batch = absorber.export_wire_batch()
    assert len(wire_batch) == 2
    wire = bytes.fromhex(wire_batch[0])
    assert len(wire) <= AMBIENT_PULSE_MAX_BYTES
    unpacked = AmbientStimulusPulse.unpack_wire(wire)
    assert unpacked.domain_host == "google.com"
    assert unpacked.category == "search"

    corrupted = bytearray(wire)
    corrupted[-1] ^= 0x01
    with pytest.raises(ValueError):
        AmbientStimulusPulse.unpack_wire(bytes(corrupted))

    # Fail-closed rejection of pixels & credentials (raises ValueError)
    for bad_key in ("screenshot", "pixels", "password", "cookie", "token", "dm_input", "keystrokes"):
        with pytest.raises(ValueError, match=bad_key):
            absorber.absorb(
                {"domain": "x.com", "topic": "feed", bad_key: "forbidden"},
                hlc_6b=(44).to_bytes(6, "big"),
            )
    assert absorber.rejected_count == 7

    # LifeDaemon integration + persistence across reload
    cfg = LifeConfig(state_dir=tmp_path / "daemon_state", node_id="life-node-1", enable_local_api=False)
    d1 = LifeDaemon(cfg)
    inq, arc_dict = d1.check_endogenous_inquiry()
    assert inq is not None and inq.dimension == "identity.who"
    assert arc_dict["action"] == "inquire_human"

    d1.ground_self_belief("identity.who", "SecDogie-Home")
    d1.ground_self_belief("relation.human", "steward:owner")
    inq_done, _ = d1.check_endogenous_inquiry()
    assert inq_done is None

    amb_ok = d1.ingest_ambient_event({"domain": "google.com", "topic": "hyperdimensional computing"})
    assert amb_ok["accepted"] is True
    with pytest.raises(ValueError, match="password"):
        d1.ingest_ambient_event({"domain": "x.com", "topic": "dm", "password": "secret"})

    fk = d1.spawn_consciousness_fork(ConsciousnessRole.DEEP_REASONER, task_boundary={"goal": "verify"})
    delta = d1.fork_manager.build_delta(
        fk,
        identity=d1.identity,
        status="verified",
        verified_discoveries=[
            {
                "discovery_id": "life-d1",
                "verified": True,
                "proof_hash": hashlib.sha256(b"ok").hexdigest(),
                "cases_verified": 4,
            }
        ],
    )
    mrep = d1.merge_consciousness_fork(delta, allowed_dids={d1.identity.did})
    assert mrep.accepted is True and mrep.added_discoveries == 1
    snap = d1.consciousness_snapshot()
    assert snap["self_model"]["beliefs"]["identity.who"]["value"] == "SecDogie-Home"

    # Restart daemon -> grounded beliefs persist and identity inquiry does NOT repeat
    d2 = LifeDaemon(cfg)
    inq_restart, _ = d2.check_endogenous_inquiry()
    assert inq_restart is None
