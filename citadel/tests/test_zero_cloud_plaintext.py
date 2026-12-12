"""PR-3 Acceptance Test: Zero Cloud Plaintext Outbound Egress Gate (R5).

Verifies:
- ``taint_local_private == 1`` (kwarg, bitmask, or tainted ``CounterfactualNode``) -> 100% ``DENY_EGRESS``.
- Canary private plaintext strings, local file paths, and local ``SDMEM001`` payloads NEVER
  appear in any outbound ``SanitizedQueryPacket`` bytes (whitelisted symbol inverse construction).
- Strictly read-only, ``<= 6`` public symbols from ``sememe_vsa`` / ``abstraction_library``,
  and wire payload ``<= 256`` bytes.
"""
from __future__ import annotations

import pytest
from secdogie_citadel.cortex.research_station import (
    MAX_SANITIZED_QUERY_BYTES,
    MAX_SANITIZED_QUERY_TERMS,
    SanitizedQueryPacket,
    build_public_symbol_whitelist,
    build_sanitized_query_packet,
)
from secdogie_citadel.mind.abstraction_library import AbstractionLibrary
from secdogie_citadel.mind.world import (
    COUNTERFACTUAL_FLAG_TAINT_LOCAL_PRIVATE,
    CounterfactualNode,
)

PRIVATE_CANARIES = (
    "CANARY_SECRET_TOKEN_99481",
    "/home/alice/.ssh/id_ed25519",
    "SDMEM001_PRIVATE_MEDICAL_RECORD_42",
    "sk-live-canary-do-not-exfiltrate-7731",
    "C:\\Users\\alice\\Documents\\tax_2026.pdf",
    "user_private_passphrase_zebra_91",
)


def test_taint_local_private_always_denies_egress() -> None:
    # 1. Explicit taint kwarg
    dec1 = build_sanitized_query_packet(["backup", "code", "verify"], taint_local_private=True)
    assert dec1.allowed is False
    assert dec1.decision == "DENY_EGRESS"
    assert dec1.reason == "taint_local_private"
    assert dec1.packet is None

    # 2. Bitmask taint_flags
    dec2 = build_sanitized_query_packet(
        ["backup", "verify"],
        taint_flags=COUNTERFACTUAL_FLAG_TAINT_LOCAL_PRIVATE,
    )
    assert dec2.allowed is False
    assert dec2.decision == "DENY_EGRESS"
    assert dec2.packet is None

    # 3. Tainted 84 B CounterfactualNode
    tainted_node = CounterfactualNode.build(
        branch_id=b"br-taint",
        parent_hlc=100,
        depth=2,
        rvq_code_16k=b"\x01" * 16,
        action_op_hash=b"\x02" * 8,
        tree_diff_hash=b"\x03" * 16,
        taint_local_private=True,
    )
    assert tainted_node.taint_local_private is True
    dec3 = build_sanitized_query_packet(["backup", "code"], source_node=tainted_node)
    assert dec3.allowed is False
    assert dec3.decision == "DENY_EGRESS"
    assert dec3.packet is None

    # 4. Non-read-only egress is unconditionally forbidden
    dec4 = build_sanitized_query_packet(["backup", "verify"], read_only=False)
    assert dec4.allowed is False
    assert dec4.decision == "DENY_EGRESS"
    assert dec4.packet is None


def test_canary_private_plaintext_100_percent_blocked_and_packet_bounded() -> None:
    lib = AbstractionLibrary()
    whitelist = build_public_symbol_whitelist(lib)
    assert "backup" in whitelist
    assert "code" in whitelist
    assert "verify" in whitelist

    # Pure private canary inputs -> 100% DENY_EGRESS
    for canary in PRIVATE_CANARIES:
        dec = build_sanitized_query_packet([canary], abstraction_library=lib)
        assert dec.allowed is False
        assert dec.decision == "DENY_EGRESS"
        assert dec.packet is None
        assert dec.dropped_unlisted >= 1

    # Mixed candidate symbols + raw hint carrying canaries:
    # ONLY whitelisted public symbols survive; ZERO canary bytes can ever leak!
    mixed_symbols = [*PRIVATE_CANARIES, "backup", "code", "verify", "disk", "file", "system", "read", "write"]
    raw_hint = "please check " + " ".join(PRIVATE_CANARIES) + " backup code verify"
    dec = build_sanitized_query_packet(
        mixed_symbols,
        raw_hint_text=raw_hint,
        abstraction_library=lib,
        hlc_ts=123456,
    )
    assert dec.allowed is True
    assert dec.decision == "ALLOW_READONLY_EGRESS"
    assert dec.packet is not None
    assert dec.packet.read_only is True
    assert 1 <= len(dec.packet.terms) <= MAX_SANITIZED_QUERY_TERMS
    assert all(t in whitelist for t in dec.packet.terms)

    wire = dec.packet.to_bytes()
    assert len(wire) <= MAX_SANITIZED_QUERY_BYTES
    wire_text = wire.decode("ascii").lower()
    for canary in PRIVATE_CANARIES:
        assert canary.lower() not in wire_text
        for frag in canary.replace("/", " ").replace("\\", " ").replace("_", " ").split():
            if len(frag) >= 5 and frag.lower() not in whitelist:
                assert frag.lower() not in wire_text

    # Round-trip deserialization check
    rebuilt = SanitizedQueryPacket.from_bytes(wire)
    assert rebuilt == dec.packet
    assert rebuilt.read_only is True


def test_packet_rejects_oversized_or_non_readonly_construction() -> None:
    with pytest.raises(ValueError):
        SanitizedQueryPacket(terms=("backup",), read_only=False)
    with pytest.raises(ValueError):
        SanitizedQueryPacket(terms=("a", "b", "c", "d", "e", "f", "g"), read_only=True)
    with pytest.raises(ValueError):
        SanitizedQueryPacket.from_bytes(b'{"d":"0","hlc":0,"ro":0,"t":["backup"],"v":1}')


def test_structured_public_identifier_slots_and_canary_rejection() -> None:
    from secdogie_citadel.cortex.research_boundary import (
        ALLOWED_PUBLIC_NAMESPACES,
        StructuredPublicIdentifier,
    )
    from secdogie_citadel.cortex.research_boundary import (
        build_sanitized_query_packet as boundary_build,
    )

    assert "rfc" in ALLOWED_PUBLIC_NAMESPACES
    assert "pypi" in ALLOWED_PUBLIC_NAMESPACES
    assert "stdlib" in ALLOWED_PUBLIC_NAMESPACES

    # Valid standards, library names, and version tuples pass cleanly without regex
    s_rfc = StructuredPublicIdentifier("rfc", "8032")
    s_pypi = StructuredPublicIdentifier("pypi", "numpy", (2, 1, 0))
    s_stdlib = StructuredPublicIdentifier("stdlib", "hashlib", (3, 12))
    s_cve = StructuredPublicIdentifier("cve", "2024-3094")
    assert s_rfc.to_wire_token() == "rfc:8032"
    assert s_pypi.to_wire_token() == "pypi:numpy@2.1.0"
    assert s_stdlib.to_wire_token() == "stdlib:hashlib@3.12"
    assert StructuredPublicIdentifier.from_wire_token("pypi:numpy@2.1.0") == s_pypi

    dec = boundary_build(
        ["verify", "CANARY_SECRET_TOKEN_99481"],
        structured_ids=[
            s_rfc,
            s_pypi,
            s_stdlib,
            s_cve,
            # Malformed / private structured slots must be dropped fail-closed!
            ("local_file", "/etc/passwd", ()),
            ("pypi", "canary_secret_99481", ()),
            ("rfc", "../../secret", ()),
        ],
        hlc_ts=4242,
    )
    assert dec.allowed is True
    assert dec.packet is not None
    assert dec.dropped_unlisted >= 4
    assert len(dec.packet.structured_ids) == 4
    assert len(dec.packet.terms) + len(dec.packet.structured_ids) <= MAX_SANITIZED_QUERY_TERMS
    wire = dec.packet.to_bytes()
    assert len(wire) <= MAX_SANITIZED_QUERY_BYTES
    assert b"canary" not in wire.lower()
    assert b"passwd" not in wire.lower()
    assert SanitizedQueryPacket.from_bytes(wire) == dec.packet

    # Taint bit STILL denies egress even when only valid StructuredPublicIdentifier slots are given!
    dec_tainted = boundary_build(structured_ids=[s_rfc, s_pypi], taint_local_private=True)
    assert dec_tainted.allowed is False
    assert dec_tainted.decision == "DENY_EGRESS"
    assert dec_tainted.packet is None

