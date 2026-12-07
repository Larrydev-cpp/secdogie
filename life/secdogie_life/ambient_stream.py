"""24/7 Zero-Pixel Cross-Site & OS A11y Ambient Semantic Stream (Milestone 101-D).

Absorbs strictly sanitized, read-only semantic focus changes when the user
browses external sites (e.g. ``google.com``, ``x.com``) or switches desktop
applications via native OS accessibility trees / optional MV3 bridge:
  - Fail-closed rejection of ALL pixel / screenshot / image / canvas fields (R3).
  - Fail-closed rejection of ALL sensitive credential/input fields (cookies,
    tokens, passwords, secrets, API keys, DM/private message inputs, forms) (R6).
  - Encodes every accepted stimulus into a compact ``<= 256 B`` binary
    ``AmbientStimulusPulse`` (magic ``SDAP``, 6B HLC, domain category, 16-byte
    16K projection digest, concise topic tag, CRC-16-CCITT checksum).
  - Cross-associates incoming topics against mounted ``SDMEM001`` v4 Coordinate
    Plates and ``ResearchStation v2`` agenda topics in read-only mode.
"""
from __future__ import annotations

import hashlib
import struct
import time
from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from secdogie_citadel.cortex import (
    FORBIDDEN_PIXEL_FIELDS,
    RVQ16KQuantizer,
    crc16_ccitt,
    extract_concept_tokens,
)

AMBIENT_PULSE_MAGIC = b"SDAP"
AMBIENT_PULSE_VERSION = 1
AMBIENT_PULSE_MAX_BYTES = 256

# Strict fail-closed key blocklist (pixels + credentials + private inputs)
FORBIDDEN_AMBIENT_KEYS: frozenset[str] = FORBIDDEN_PIXEL_FIELDS | frozenset(
    {
        "api_key",
        "apikey",
        "auth",
        "authorization",
        "bearer",
        "cookie",
        "cookies",
        "credit_card",
        "cvv",
        "dm_input",
        "form_value",
        "input_value",
        "keystroke",
        "keystrokes",
        "passwd",
        "password",
        "private_key",
        "private_message",
        "secret",
        "session_cookie",
        "session_token",
        "ssn",
        "token",
    }
)

DOMAIN_CATEGORIES: tuple[str, ...] = (
    "other",
    "search",
    "social_feed",
    "code_forge",
    "research",
    "docs",
    "local_app",
    "news",
)
_CAT_TO_ID: dict[str, int] = {name: i for i, name in enumerate(DOMAIN_CATEGORIES)}
_ID_TO_CAT: dict[int, str] = {i: name for i, name in enumerate(DOMAIN_CATEGORIES)}

_HEADER_STRUCT = struct.Struct("<4sBB6s16sHB")  # magic(4) ver(1) cat(1) hlc(6) coord16(16) dwell_s(2) topic_len(1) = 31 B
assert _HEADER_STRUCT.size == 31


def find_forbidden_ambient_key(obj: Any) -> str | None:
    """Recursively detect any pixel, credential, or private-input field (fail-closed)."""
    if obj is None or not isinstance(obj, (Mapping, list, tuple)):
        return None
    stack: list[Any] = [obj]
    while stack:
        cur = stack.pop()
        if isinstance(cur, Mapping):
            for k, v in cur.items():
                if str(k).strip().lower() in FORBIDDEN_AMBIENT_KEYS:
                    return str(k)
                if isinstance(v, (Mapping, list, tuple)):
                    stack.append(v)
        elif isinstance(cur, (list, tuple)):
            for item in cur:
                if isinstance(item, (Mapping, list, tuple)):
                    stack.append(item)
    return None


def classify_domain_category(host_or_url: str) -> tuple[str, str]:
    """Return ``(normalized_host, category)`` stripping paths, query strings & fragments."""
    raw = str(host_or_url or "").strip().lower()
    if "://" in raw:
        host = (urlparse(raw).hostname or "").strip().lower()
    else:
        host = raw.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0].split(":", 1)[0].strip().lower()
    if host.startswith("www."):
        host = host[4:]
    if not host:
        return "local", "local_app"
    if host in ("google.com", "bing.com", "duckduckgo.com", "kagi.com", "search.brave.com") or host.endswith(".google.com"):
        return host, "search"
    if host in ("x.com", "twitter.com", "bsky.app", "mastodon.social", "reddit.com", "news.ycombinator.com"):
        return host, "social_feed"
    if host in ("github.com", "gitlab.com", "codeberg.org", "bitbucket.org"):
        return host, "code_forge"
    if host in ("arxiv.org", "scholar.google.com", "openreview.net", "pubmed.ncbi.nlm.nih.gov", "semanticscholar.org"):
        return host, "research"
    if host.startswith("docs.") or host in ("developer.mozilla.org", "wikipedia.org") or host.endswith(".wikipedia.org"):
        return host, "docs"
    return host[:64], "other"


def _sanitize_topic(raw: str, *, max_bytes: int = 96) -> str:
    clean = " ".join(str(raw or "").replace("\x00", " ").split()).strip()
    enc = clean.encode("utf-8")
    if len(enc) <= max_bytes:
        return clean
    return enc[:max_bytes].decode("utf-8", errors="ignore").strip()


@dataclass(frozen=True)
class AmbientStimulusPulse:
    """Compact ``<= 256 B`` non-pixel semantic focus pulse with CRC-16-CCITT parity."""

    category: str
    domain_host: str
    topic: str
    hlc_6b: bytes
    coord_digest_16b: bytes
    dwell_sec: int = 0
    source: str = "os_a11y"  # "os_a11y" | "mv3_bridge" | "edge_sync"
    created_at: float = 0.0

    def pack_wire(self) -> bytes:
        cat_id = _CAT_TO_ID.get(self.category, 0)
        hlc = self.hlc_6b if len(self.hlc_6b) == 6 else (0).to_bytes(6, "big")
        cdig = self.coord_digest_16b if len(self.coord_digest_16b) == 16 else hashlib.blake2b(self.coord_digest_16b, digest_size=16).digest()
        label = f"{self.domain_host}|{self.topic}".encode()[: AMBIENT_PULSE_MAX_BYTES - _HEADER_STRUCT.size - 2]
        hdr = _HEADER_STRUCT.pack(
            AMBIENT_PULSE_MAGIC,
            AMBIENT_PULSE_VERSION,
            cat_id,
            hlc,
            cdig,
            max(0, min(65535, int(self.dwell_sec))),
            len(label),
        )
        body = hdr + label
        crc = crc16_ccitt(body)
        pkt = body + struct.pack("<H", crc)
        assert len(pkt) <= AMBIENT_PULSE_MAX_BYTES, f"AmbientStimulusPulse exceeded 256B: {len(pkt)}"
        return pkt

    @classmethod
    def unpack_wire(cls, raw: bytes) -> AmbientStimulusPulse:
        if len(raw) < _HEADER_STRUCT.size + 2 or len(raw) > AMBIENT_PULSE_MAX_BYTES:
            raise ValueError(f"invalid AmbientStimulusPulse length: {len(raw)}")
        body, crc_raw = raw[:-2], raw[-2:]
        expected_crc = struct.unpack("<H", crc_raw)[0]
        if crc16_ccitt(body) != expected_crc:
            raise ValueError("AmbientStimulusPulse CRC-16 mismatch")
        magic, ver, cat_id, hlc, cdig, dwell_s, tlen = _HEADER_STRUCT.unpack(body[: _HEADER_STRUCT.size])
        if magic != AMBIENT_PULSE_MAGIC or ver != AMBIENT_PULSE_VERSION:
            raise ValueError("invalid AmbientStimulusPulse header")
        label = body[_HEADER_STRUCT.size : _HEADER_STRUCT.size + tlen].decode("utf-8", errors="replace")
        if "|" in label:
            host, topic = label.split("|", 1)
        else:
            host, topic = "local", label
        return cls(
            category=_ID_TO_CAT.get(cat_id, "other"),
            domain_host=host,
            topic=topic,
            hlc_6b=hlc,
            coord_digest_16b=cdig,
            dwell_sec=dwell_s,
        )

    def to_dict(self) -> dict[str, Any]:
        wire = self.pack_wire()
        return {
            "schema": "secdogie.ambient_pulse.v1",
            "category": self.category,
            "domain_host": self.domain_host,
            "topic": self.topic,
            "hlc_hex": self.hlc_6b.hex(),
            "coord_digest_hex": self.coord_digest_16b.hex(),
            "dwell_sec": self.dwell_sec,
            "source": self.source,
            "wire_bytes": len(wire),
            "wire_hex": wire.hex(),
            "created_at": round(float(self.created_at), 3),
        }


class AmbientStreamAbsorber:
    """Ingests sanitized non-pixel ambient focus events and associates them with local memory."""

    def __init__(
        self,
        *,
        quantizer: RVQ16KQuantizer | None = None,
        max_buffer: int = 128,
    ) -> None:
        self.quantizer = quantizer or RVQ16KQuantizer(codebook_size=64, seed=16384)
        self._pulses: deque[AmbientStimulusPulse] = deque(maxlen=max(8, int(max_buffer)))
        self._rejected_count = 0

    def __len__(self) -> int:
        return len(self._pulses)

    @property
    def rejected_count(self) -> int:
        return self._rejected_count

    def recent_pulses(self, *, limit: int = 16) -> tuple[AmbientStimulusPulse, ...]:
        items = list(self._pulses)
        return tuple(items[-max(1, int(limit)) :])

    def absorb(
        self,
        raw_event: Mapping[str, Any],
        *,
        hlc_6b: bytes,
        memory_pool: Any | None = None,
        research_agenda: Any | None = None,
    ) -> dict[str, Any]:
        """Validate fail-closed, pack ``<= 256 B`` pulse, and compute read-only associations."""
        bad_key = find_forbidden_ambient_key(raw_event)
        if bad_key is not None:
            self._rejected_count += 1
            raise ValueError(f"forbidden ambient field rejected fail-closed: {bad_key}")

        host_in = str(raw_event.get("domain") or raw_event.get("host") or raw_event.get("url") or "")
        host, category = classify_domain_category(host_in)
        topic = _sanitize_topic(str(raw_event.get("topic") or raw_event.get("title") or raw_event.get("focus") or ""))
        if not topic:
            self._rejected_count += 1
            raise ValueError("ambient event requires a non-empty sanitized topic/title")
        dwell_sec = max(0, min(65535, int(raw_event.get("dwell_sec", 0) or 0)))
        source = str(raw_event.get("source") or "os_a11y")
        if source not in ("os_a11y", "mv3_bridge", "edge_sync"):
            source = "os_a11y"

        # Project sanitized topic into canonical 16K basis and digest to 16 bytes
        proj = self.quantizer.project_text_16k(f"{category} {host} {topic}")
        cdig = hashlib.blake2b(proj.tobytes(), person=b"sd-amb16", digest_size=16).digest()
        pulse = AmbientStimulusPulse(
            category=category,
            domain_host=host,
            topic=topic,
            hlc_6b=hlc_6b,
            coord_digest_16b=cdig,
            dwell_sec=dwell_sec,
            source=source,
            created_at=time.time(),
        )
        wire = pulse.pack_wire()
        self._pulses.append(pulse)

        # Read-only associative recall against mounted SDMEM001 v4 plates / shards
        memory_links: list[dict[str, Any]] = []
        if memory_pool is not None and len(memory_pool) > 0:
            res = memory_pool.query_text(topic, top_k=3, probe_k=8)
            for h in res.hits:
                if float(h.similarity) >= 0.30:
                    memory_links.append({"concept_id": h.concept_id, "similarity": round(float(h.similarity), 4)})

        # Read-only cross-link against ResearchStation agenda problems
        topic_toks = set(extract_concept_tokens(f"{category} {topic}"))
        research_links: list[str] = []
        if research_agenda is not None and topic_toks:
            for prob in research_agenda.list_problems():
                ptoks = set(extract_concept_tokens(f"{prob.title} {' '.join(prob.tags)}"))
                if topic_toks & ptoks:
                    research_links.append(prob.problem_id)

        return {
            "accepted": True,
            "pulse": pulse.to_dict(),
            "wire_bytes": len(wire),
            "memory_links": memory_links,
            "research_links": research_links[:4],
        }

    def export_wire_batch(self, *, limit: int = 16) -> list[str]:
        return [p.pack_wire().hex() for p in self.recent_pulses(limit=limit)]

    def import_wire_batch(self, hex_packets: Sequence[str]) -> int:
        added = 0
        seen = {p.pack_wire() for p in self._pulses}
        for hx in hex_packets:
            raw = bytes.fromhex(hx)
            pulse = AmbientStimulusPulse.unpack_wire(raw)
            if raw not in seen:
                self._pulses.append(pulse)
                seen.add(raw)
                added += 1
        return added


__all__ = [
    "AMBIENT_PULSE_MAGIC",
    "AMBIENT_PULSE_MAX_BYTES",
    "AMBIENT_PULSE_VERSION",
    "DOMAIN_CATEGORIES",
    "FORBIDDEN_AMBIENT_KEYS",
    "AmbientStimulusPulse",
    "AmbientStreamAbsorber",
    "classify_domain_category",
    "find_forbidden_ambient_key",
]
