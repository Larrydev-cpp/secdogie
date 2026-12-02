"""Three-Channel Fuzzy Associative Recall Engine (``mind/fuzzy_recall.py``).

Solves prefix-typo and partial-information recall failures (e.g., mistyping
``Higgsfield`` as ``hug...`` / ``hugfield`` / ``higfield``, or mistyping Chinese
homophones) without regular expressions or third-party pretrained weights:

1. **Phonetic Skeleton Channel**:
   - English: deterministic Double-Metaphone-inspired consonant skeleton
     (``hugfield`` and ``higgsfield`` share ``HKFLT`` / prefix ``HK``).
   - Chinese: lightweight toneless Pinyin initial/syllable skeleton for
     common homophone confusion pairs.
2. **Subword Char 2/3-gram LSH Channel**:
   - Locality-sensitive 128-bit signature + exact 2/3-gram Dice/Jaccard overlap
     that does NOT depend on an exact leading character match.
3. **ACT-R Working Memory Spreading Activation Channel**:
   - Combines live ACT-R activation from ``WorkingMemory`` (4–7 hot focus slots
     plus 152-byte cold traces) with Sememe-VSA & tag overlap so contextually
     active topics (e.g., recently discussing AI video generation) lift the
     exact intended entity to Top-1 even from a truncated prefix like ``hug...``.

Confirmed candidates can be bound directly into ``LearnedAliasStore`` as
128-byte Sememe-VSA coordinates so future occurrences resolve in < 1 ms.
"""
from __future__ import annotations

import hashlib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from ..cortex.sememe_vsa import (
    LearnedAlias,
    LearnedAliasStore,
    encode_packed,
    hamming_similarity_bytes,
)

# Lightweight toneless Pinyin map for common Chinese homophone/typo characters (no external dep, no regex).
_ZH_PINYIN: dict[str, str] = {
    "视": "shi", "频": "pin", "屏": "ping", "生": "sheng", "成": "cheng", "城": "cheng",
    "杀": "sha", "沙": "sha", "毒": "du", "度": "du", "软": "ruan", "件": "jian", "建": "jian",
    "黑": "hei", "洞": "dong", "动": "dong", "代": "dai", "码": "ma", "买": "mai",
    "下": "xia", "载": "zai", "栽": "zai", "在": "zai", "天": "tian", "气": "qi", "起": "qi",
    "备": "bei", "份": "fen", "分": "fen", "贝": "bei", "珊": "shan", "瑚": "hu", "山": "shan", "湖": "hu",
    "图": "tu", "标": "biao", "表": "biao", "文": "wen", "档": "dang", "当": "dang",
    "整": "zheng", "理": "li", "里": "li", "桌": "zhuo", "面": "mian", "免": "mian",
    "工": "gong", "具": "ju", "局": "ju", "模": "mo", "型": "xing", "行": "xing",
    "节": "jie", "点": "dian", "电": "dian", "脑": "nao", "手": "shou", "机": "ji",
    "配": "pei", "对": "dui", "签": "qian", "名": "ming", "明": "ming", "网": "wang", "页": "ye",
    "搜": "sou", "索": "suo", "所": "suo", "推": "tui", "演": "yan", "研": "yan",
    "测": "ce", "试": "shi", "事": "shi", "编": "bian", "译": "yi", "易": "yi",
    "云": "yun", "端": "duan", "边": "bian", "缘": "yuan", "园": "yuan", "花": "hua",
    "油": "you", "画": "hua", "水": "shui", "滴": "di", "海": "hai", "洋": "yang",
    "神": "shen", "经": "jing", "元": "yuan", "思": "si", "考": "kao", "联": "lian", "想": "xiang",
}

_STRIP_CHARS = " \t\r\n.,!?;:()[]{}<>\"'“”‘’。，！？；：…~·-_"
_VOWELS = frozenset("aeiouy")

# Common English greetings & high-frequency conversational words that must NEVER trigger fuzzy entity recall
# or pollute LearnedAliasStore (e.g., "hi" must never map to "Higgsfield"). Zero regex.
_COMMON_ENGLISH_WORDS: frozenset[str] = frozenset(
    {
        "hi", "hey", "hello", "hola", "yo", "sup",
        "ok", "okay", "kk", "yes", "yeah", "yep", "no", "nope", "nah",
        "thanks", "thank", "thx", "ty", "bye", "goodbye", "cya",
        "good", "great", "nice", "cool", "sure", "fine", "well",
        "wow", "hmm", "huh", "haha", "lol", "lmao", "omg",
        "please", "sorry", "excuse", "pardon",
        "what", "why", "how", "who", "when", "where", "which",
        "help", "test", "ping", "pong", "wait", "stop", "done", "next",
        "the", "and", "for", "are", "but", "not", "you", "all", "can",
        "had", "her", "was", "one", "our", "out", "day", "get", "has",
        "him", "his", "man", "new", "now", "old", "see", "two", "way",
        "did", "let", "put", "say", "she", "too", "use", "this", "that",
        "with", "from", "have", "they", "will", "just", "like", "know",
        "here", "there", "about", "more", "some", "very", "back", "work",
    }
)


def _has_trailing_ellipsis(text: str) -> bool:
    s = (text or "").rstrip()
    return s.endswith("...") or s.endswith("…") or s.endswith("..")


def _clean_query(text: str) -> str:
    raw = (text or "").strip(_STRIP_CHARS).lower()
    # Strip trailing ellipsis / dots like "hug..." -> "hug"
    while raw.endswith(".") or raw.endswith("…"):
        raw = raw[:-1].rstrip()
    return raw


def is_eligible_fuzzy_query(raw_query: str) -> bool:
    """Hard gate preventing short/greeting/common English words from triggering fuzzy entity recall.

    Rules (zero regex):
    - Pure-ASCII English queries require alphanumeric length >= 3 (or >= 2 when carrying an explicit
      trailing ellipsis, though common greetings like ``hi...`` are still blocked), at most 2 tokens
      unless ellipsis-terminated, and must not be a common English greeting or stopword.
    - Queries containing CJK require at least 2 alphanumeric/CJK characters.
    """
    q = _clean_query(raw_query)
    if not q:
        return False
    has_ellipsis = _has_trailing_ellipsis(raw_query)
    has_cjk = any(_is_cjk(ch) for ch in q)
    alnum = "".join(ch for ch in q if ch.isalnum() or _is_cjk(ch))
    if not alnum:
        return False

    if not has_cjk:
        tokens = [tok for tok in q.split() if tok]
        if len(tokens) > 2 and not has_ellipsis:
            return False
        if q in _COMMON_ENGLISH_WORDS or alnum in _COMMON_ENGLISH_WORDS:
            return False
        if len(tokens) == 2 and all(t in _COMMON_ENGLISH_WORDS for t in tokens):
            return False
        min_len = 2 if has_ellipsis else 3
        if len(alnum) < min_len:
            return False
        return True

    return len(alnum) >= 2


def _is_cjk(ch: str) -> bool:
    o = ord(ch)
    return 0x4E00 <= o <= 0x9FFF or 0x3400 <= o <= 0x4DBF


def english_phonetic_skeleton(text: str) -> str:
    """Deterministic Double-Metaphone-inspired ASCII consonant skeleton (zero regex).

    Maps phonetic confusions onto shared consonant classes so ``hugfield`` and
    ``higgsfield`` produce matching skeletons (``HKFLT`` vs ``HKFLT`` / ``HKSFLT``).
    """
    s = "".join(ch for ch in _clean_query(text) if ch.isalpha() and ch.isascii())
    if not s:
        return ""
    out: list[str] = []
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        nxt = s[i + 1] if i + 1 < n else ""
        # Keep initial H/vowel anchor; collapse internal vowels
        if i == 0 and ch in _VOWELS:
            out.append("A")
            i += 1
            continue
        if ch in _VOWELS:
            i += 1
            continue
        if ch == "p" and nxt == "h":
            code = "F"
            i += 2
        elif ch == "g" and nxt == "h":
            code = "K" if i < 3 else ""
            i += 2
        elif ch == "c" and nxt in ("h", "k"):
            code = "K"
            i += 2
        elif ch == "s" and nxt == "h":
            code = "S"
            i += 2
        elif ch == "t" and nxt == "h":
            code = "T"
            i += 2
        elif ch == "w" and nxt == "h":
            code = "W"
            i += 2
        elif ch == "h":
            code = "H" if i == 0 else ""
            i += 1
        elif ch in ("g", "k", "c", "q", "x"):
            code = "K"
            i += 1
        elif ch in ("b", "p"):
            code = "P"
            i += 1
        elif ch in ("f", "v"):
            code = "F"
            i += 1
        elif ch in ("d", "t"):
            code = "T"
            i += 1
        elif ch in ("s", "z"):
            code = "S"
            i += 1
        elif ch in ("m", "n"):
            code = "N"
            i += 1
        elif ch in ("l", "r"):
            code = ch.upper()
            i += 1
        elif ch == "j":
            code = "J"
            i += 1
        elif ch == "w":
            code = "W"
            i += 1
        else:
            code = ch.upper()
            i += 1
        if code and (not out or out[-1] != code):
            out.append(code)
    return "".join(out)


def chinese_pinyin_skeleton(text: str) -> str:
    """Toneless Pinyin skeleton for CJK text (zero regex, pure stdlib dict)."""
    parts: list[str] = []
    for ch in _clean_query(text):
        if _is_cjk(ch):
            py = _ZH_PINYIN.get(ch)
            if py:
                # Normalize confusing nasal finals (in/ing, en/eng, an/ang)
                if py.endswith("ng") and len(py) > 3:
                    py = py[:-1]
                parts.append(py)
            else:
                parts.append(ch)
    return " ".join(parts)


def phonetic_skeleton(text: str) -> str:
    """Unified bilingual phonetic skeleton (ASCII consonant skeleton + CJK toneless pinyin)."""
    en = english_phonetic_skeleton(text)
    zh = chinese_pinyin_skeleton(text)
    if en and zh:
        return f"{en}|{zh}"
    return en or zh


def _edit_distance(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        curr = [i]
        for j, cb in enumerate(b, start=1):
            cost = 0 if ca == cb else 1
            curr.append(min(curr[-1] + 1, prev[j] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def phonetic_similarity(query: str, target: str) -> float:
    """Phonetic similarity in [0.0, 1.0], tolerant of both internal consonant swaps and truncated prefixes."""
    qa = phonetic_skeleton(query)
    tb = phonetic_skeleton(target)
    if not qa or not tb:
        return 0.0
    if qa == tb:
        return 1.0
    # Prefix-truncated query (e.g., "hug..." -> "HK" vs "Higgsfield" -> "HKSFLT" or "HKFLT")
    short, long_s = (qa, tb) if len(qa) <= len(tb) else (tb, qa)
    prefix_bonus = 0.0
    if len(short) >= 2 and long_s.startswith(short):
        prefix_bonus = 0.72 + 0.25 * (len(short) / max(1, len(long_s)))
    # Subsequence coverage bonus (e.g., "HKFLT" inside "HKSFLT" -> 5/6)
    pos = 0
    for ch in long_s:
        if pos < len(short) and ch == short[pos]:
            pos += 1
    subseq_ratio = pos / max(1, len(short))
    subseq_score = 0.0
    if len(short) >= 3 and subseq_ratio >= 0.85:
        subseq_score = 0.65 * subseq_ratio * (0.55 + 0.45 * (len(short) / max(1, len(long_s))))

    dist = _edit_distance(qa, tb)
    edit_sim = max(0.0, 1.0 - dist / max(len(qa), len(tb)))
    return max(edit_sim, prefix_bonus, subseq_score)


def char_ngrams(text: str) -> frozenset[str]:
    """Extract interior character 2-grams and 3-grams without anchoring on the first character."""
    s = "".join(ch for ch in _clean_query(text) if ch.isalnum() or _is_cjk(ch))
    if not s:
        return frozenset()
    if len(s) == 1:
        return frozenset({s})
    grams: set[str] = set()
    for i in range(len(s) - 1):
        grams.add(s[i : i + 2])
    for i in range(len(s) - 2):
        grams.add(s[i : i + 3])
    return frozenset(grams)


def subword_lsh_signature(text: str) -> bytes:
    """128-bit (16-byte) SimHash/LSH signature over character 2/3-grams (first-letter agnostic)."""
    grams = char_ngrams(text)
    if not grams:
        return bytes(16)
    acc = [0] * 128
    for g in grams:
        digest = hashlib.blake2b(g.encode("utf-8"), digest_size=16, person=b"sd-lsh-1").digest()
        for bi in range(128):
            bit = (digest[bi >> 3] >> (7 - (bi & 7))) & 1
            acc[bi] += 1 if bit else -1
    out = bytearray(16)
    for bi in range(128):
        if acc[bi] > 0 or (acc[bi] == 0 and (bi & 1) == 1):
            out[bi >> 3] |= 1 << (7 - (bi & 7))
    return bytes(out)


def subword_similarity(query: str, target: str) -> float:
    """Subword 2/3-gram + LSH similarity in [0.0, 1.0] (resilient to mistyped first letters)."""
    gq = char_ngrams(query)
    gt = char_ngrams(target)
    if not gq or not gt:
        return 0.0
    inter = len(gq & gt)
    dice = (2.0 * inter) / (len(gq) + len(gt))
    # Containment score handles truncated queries ("hug" / "field" vs "higgsfield")
    contain = inter / max(1, min(len(gq), len(gt)))
    sig_q = subword_lsh_signature(query)
    sig_t = subword_lsh_signature(target)
    diff_bits = sum(bin(a ^ b).count("1") for a, b in zip(sig_q, sig_t, strict=True))
    lsh_sim = max(0.0, 1.0 - 2.0 * diff_bits / 128.0)
    return min(1.0, max(dice, 0.72 * contain + 0.28 * dice, 0.5 * lsh_sim + 0.5 * dice))


@dataclass(frozen=True)
class RecallEntity:
    """One entity indexed in the Fuzzy Associative Recall engine."""

    canonical: str
    aliases: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()
    description: str = ""
    kind: str = "entity"
    vsa_coord: bytes = b""
    phonetic: str = ""
    lsh_sig: bytes = b""

    def all_surfaces(self) -> tuple[str, ...]:
        return (self.canonical, *self.aliases)


@dataclass(frozen=True)
class FuzzyCandidate:
    """Ranked fuzzy associative recall candidate with per-channel score breakdown."""

    canonical: str
    score: float
    phonetic_score: float
    subword_score: float
    context_score: float
    kind: str = "entity"
    description: str = ""
    matched_surface: str = ""


class FuzzyAssociativeRecall:
    """Three-channel fuzzy recall engine: Phonetic + Char 2/3-gram LSH + ACT-R Context."""

    def __init__(
        self,
        *,
        w_phonetic: float = 0.42,
        w_subword: float = 0.36,
        w_context: float = 0.22,
    ) -> None:
        self.w_phonetic = float(w_phonetic)
        self.w_subword = float(w_subword)
        self.w_context = float(w_context)
        self._entities: dict[str, RecallEntity] = {}

    def __len__(self) -> int:
        return len(self._entities)

    def register(
        self,
        canonical: str,
        *,
        aliases: Iterable[str] = (),
        tags: Iterable[str] = (),
        description: str = "",
        kind: str = "entity",
    ) -> RecallEntity:
        name = (canonical or "").strip()
        if not name:
            raise ValueError("canonical name must be non-empty")
        al = tuple(dict.fromkeys(a.strip() for a in aliases if a and a.strip()))
        tg = tuple(dict.fromkeys(t.strip() for t in tags if t and t.strip()))
        rich_text = " ".join(part for part in (name, " ".join(tg), description) if part)
        ent = RecallEntity(
            canonical=name,
            aliases=al,
            tags=tg,
            description=description.strip(),
            kind=kind,
            vsa_coord=encode_packed(rich_text),
            phonetic=phonetic_skeleton(name),
            lsh_sig=subword_lsh_signature(name),
        )
        self._entities[name.lower()] = ent
        return ent

    def register_many(self, specs: Iterable[dict]) -> int:
        added = 0
        for sp in specs:
            self.register(
                str(sp["canonical"]),
                aliases=sp.get("aliases", ()),
                tags=sp.get("tags", ()),
                description=str(sp.get("description", "")),
                kind=str(sp.get("kind", "entity")),
            )
            added += 1
        return added

    def _context_score(
        self,
        ent: RecallEntity,
        *,
        working_memory=None,
        context_cues: Sequence[str] = (),
    ) -> float:
        """Compute ACT-R working-memory spreading activation + cue overlap in [0.0, 1.0]."""
        best = 0.0
        ent_blob = " ".join((ent.canonical, *ent.aliases, *ent.tags, ent.description)).lower()

        # 1. Direct context cues (e.g. recent conversation topic terms)
        for cue in context_cues:
            c = _clean_query(cue)
            if not c:
                continue
            if c in ent_blob or any(c in t.lower() or t.lower() in c for t in ent.tags):
                best = max(best, 0.92)
            else:
                sim = hamming_similarity_bytes(encode_packed(c), ent.vsa_coord)
                if sim > 0.15:
                    best = max(best, min(0.85, sim * 1.4))

        # 2. ACT-R WorkingMemory spreading activation from 4–7 hot focus slots + cold traces
        if working_memory is not None:
            try:
                ranked = working_memory.rank(query="", reactivate_cold=False)
            except Exception:  # noqa: BLE001
                ranked = []
            for idx, item in enumerate(ranked[:7]):
                fe = item.entity
                decay_rank = 1.0 / (1.0 + 0.18 * idx)
                fe_text = f"{fe.label} {fe.context} {fe.kind}".lower()
                # Exact entity or tag overlap with an active working-memory focus
                if ent.canonical.lower() in fe_text or any(t.lower() in fe_text for t in ent.tags if len(t) >= 2):
                    best = max(best, min(1.0, 0.95 * decay_rank))
                    continue
                if fe.vsa_coord and len(fe.vsa_coord) == len(ent.vsa_coord):
                    v_sim = hamming_similarity_bytes(fe.vsa_coord, ent.vsa_coord)
                    if v_sim > 0.12:
                        best = max(best, min(0.90, v_sim * 1.6 * decay_rank))
        return best

    def suggest(
        self,
        query: str,
        *,
        working_memory=None,
        context_cues: Sequence[str] = (),
        top_k: int = 3,
        min_score: float = 0.55,
        min_margin: float = 0.10,
    ) -> list[FuzzyCandidate]:
        """Return Top-K fuzzy recall candidates ranked by phonetic + subword LSH + ACT-R context.

        Never mutates ``LearnedAliasStore``. Enforces three hard gates before returning candidates:
        1. Input eligibility gate (``is_eligible_fuzzy_query``: ASCII len >= 3 or explicit ellipsis,
           non-greeting / non-common English stopword).
        2. Absolute score floor (``top1.score >= min_score``).
        3. Separation margin over runner-up (``top1.score - top2.score >= min_margin``).
        """
        if not is_eligible_fuzzy_query(query) or not self._entities:
            return []
        q = _clean_query(query)
        hot = getattr(working_memory, "hot_entities", ()) if working_memory is not None else ()
        if callable(hot):
            hot = hot()
        has_context = bool(context_cues) or bool(hot)
        scored: list[FuzzyCandidate] = []
        for ent in self._entities.values():
            best_p = 0.0
            best_s = 0.0
            best_surface = ent.canonical
            for surf in ent.all_surfaces():
                p_sim = phonetic_similarity(q, surf)
                s_sim = subword_similarity(q, surf)
                # Direct prefix match bonus only for prefixes of length >= 3 (never 2-letter words like "hi")
                s_low = _clean_query(surf)
                if len(q) >= 3 and s_low.startswith(q):
                    s_sim = max(s_sim, 0.78 + 0.20 * (len(q) / max(1, len(s_low))))
                if (p_sim + s_sim) > (best_p + best_s):
                    best_p, best_s, best_surface = p_sim, s_sim, surf

            # Require at least minimal lexical/phonetic signal so unrelated context alone never hallucinates
            if max(best_p, best_s) < 0.22:
                continue

            c_sim = self._context_score(ent, working_memory=working_memory, context_cues=context_cues)
            if has_context:
                combined = self.w_phonetic * best_p + self.w_subword * best_s + self.w_context * c_sim
                # Extra synergy boost when BOTH phonetic/subword AND working-memory context agree!
                if c_sim >= 0.50 and max(best_p, best_s) >= 0.45:
                    combined = min(1.0, combined + 0.18 * c_sim)
            else:
                # Re-normalize phonetic + subword weights when no working-memory context is present
                denom = self.w_phonetic + self.w_subword or 1.0
                combined = (self.w_phonetic * best_p + self.w_subword * best_s) / denom

            scored.append(
                FuzzyCandidate(
                    canonical=ent.canonical,
                    score=round(min(1.0, combined), 4),
                    phonetic_score=round(best_p, 4),
                    subword_score=round(best_s, 4),
                    context_score=round(c_sim, 4),
                    kind=ent.kind,
                    description=ent.description,
                    matched_surface=best_surface,
                )
            )

        if not scored:
            return []
        scored.sort(key=lambda c: (-c.score, -c.context_score, -c.phonetic_score, c.canonical))
        if scored[0].score < min_score:
            return []
        if min_margin > 0.0 and len(scored) >= 2 and (scored[0].score - scored[1].score) < min_margin:
            return []
        return [c for c in scored if c.score >= min_score][: max(1, int(top_k))]

    def learn_verified(
        self,
        typo_or_abbr: str,
        canonical: str,
        *,
        alias_store: LearnedAliasStore,
        source: str = "fuzzy-verified",
        user_confirmed: bool = False,
        web_verified: bool = False,
    ) -> LearnedAlias:
        """Bind a verified typo/abbreviation to the canonical entity's 128-byte coordinate.

        Refuses silent/unconfirmed writes and refuses common/ineligible tokens (such as ``hi``)
        so ``LearnedAliasStore`` can never be polluted by accidental fuzzy matches.
        """
        if not (user_confirmed or web_verified):
            raise ValueError(
                "Refusing silent write to LearnedAliasStore: set user_confirmed=True or web_verified=True"
            )
        if not is_eligible_fuzzy_query(typo_or_abbr):
            raise ValueError(f"Refusing to bind ineligible or common-word token {typo_or_abbr!r} as alias")
        ent = self._entities.get(canonical.strip().lower())
        expansion = ent.canonical if ent is not None else canonical.strip()
        # Also register the typo as an alias inside this recall index for immediate consistency
        if ent is not None and typo_or_abbr.strip() not in ent.aliases:
            self.register(
                ent.canonical,
                aliases=(*ent.aliases, typo_or_abbr.strip()),
                tags=ent.tags,
                description=ent.description,
                kind=ent.kind,
            )
        return alias_store.learn(typo_or_abbr, expansion, source=source)


DEFAULT_RECALL_SEEDS: tuple[dict, ...] = (
    {"canonical": "Higgsfield", "aliases": ("Higgsfield AI",), "tags": ("视频生成", "AI视频", "AI工具", "video", "generation"), "description": "AI video generation platform", "kind": "tool"},
    {"canonical": "Cloudflare", "aliases": ("Cloudflare Pages", "Cloudflare Workers"), "tags": ("边缘计算", "CDN", "Workers", "Durable Objects", "HTTPS", "edge"), "description": "Global edge platform and Workers runtime", "kind": "platform"},
    {"canonical": "PySide6", "aliases": ("Qt6", "PySide"), "tags": ("桌面", "GUI", "QML", "Python"), "description": "Official Qt for Python UI framework", "kind": "library"},
    {"canonical": "WebRTC", "aliases": ("RTCDataChannel",), "tags": ("P2P", "点对点", "信令", "局域网", "隧道"), "description": "Peer-to-peer real-time transport", "kind": "protocol"},
    {"canonical": "Ed25519", "aliases": ("Curve25519",), "tags": ("签名", "密钥", "Gate2", "DID", "crypto"), "description": "Edwards-curve digital signature scheme", "kind": "crypto"},
    {"canonical": "BitNet", "aliases": ("BitNet b1.58", "bitnet.cpp"), "tags": ("1.58bit", "三值", "稀疏", "量化", "模型", "inference"), "description": "1.58-bit ternary neural network architecture", "kind": "architecture"},
    {"canonical": "SecDogie", "aliases": ("secdogie.com", "SecDogie Studio"), "tags": ("伴侣", "珊瑚", "多节点", "桌面代理", "companion"), "description": "Local-first distributed AI companion", "kind": "product"},
    {"canonical": "Python", "aliases": ("CPython", "pytest"), "tags": ("代码", "脚本", "编程", "测试", "code"), "description": "Python programming language", "kind": "language"},
    {"canonical": "TypeScript", "aliases": ("TS",), "tags": ("前端", "类型", "WASM", "browser"), "description": "Typed superset of JavaScript", "kind": "language"},
    {"canonical": "Kubernetes", "aliases": ("K8s",), "tags": ("容器", "集群", "调度", "cluster"), "description": "Container orchestration system", "kind": "platform"},
    {"canonical": "Rust", "aliases": ("Cargo", "wasm32"), "tags": ("系统编程", "WASM", "内存安全", "graph"), "description": "Systems programming language", "kind": "language"},
    {"canonical": "GitHub", "aliases": ("GitHub Actions",), "tags": ("代码仓库", "OAuth", "CI", "PR", "git"), "description": "Git repository hosting and CI platform", "kind": "platform"},
)


def default_fuzzy_recall() -> FuzzyAssociativeRecall:
    """Create a ``FuzzyAssociativeRecall`` instance seeded with core platform & AI tool entities."""
    engine = FuzzyAssociativeRecall()
    engine.register_many(DEFAULT_RECALL_SEEDS)
    return engine


__all__ = [
    "DEFAULT_RECALL_SEEDS",
    "FuzzyAssociativeRecall",
    "FuzzyCandidate",
    "RecallEntity",
    "char_ngrams",
    "chinese_pinyin_skeleton",
    "default_fuzzy_recall",
    "english_phonetic_skeleton",
    "is_eligible_fuzzy_query",
    "phonetic_similarity",
    "phonetic_skeleton",
    "subword_lsh_signature",
    "subword_similarity",
]
