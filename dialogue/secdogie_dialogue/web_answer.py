"""Zero-API-key lightweight web search & local reply synthesis for non-task questions.

Runs strictly outside ``citadel/cortex/`` (zero impact on SNN/VSA decision paths
or ``test_no_text.py``). When no external LLM API key is configured—or when an
external model fails and falls back to local mode—this module answers ``ask``
questions via lightweight public endpoints (Wikipedia Summary API, wttr.in for
weather, DuckDuckGo Instant Answer / HTML) and formats every response through
``MicroPlanner`` so users always get natural conversational answers instead of
internal cortex self-classification dumps.

Uses Python standard library only (zero new dependencies, zero pretrained weights).
"""
from __future__ import annotations

import html
import json
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass

from .microplanner import MicroPlanner

Fetcher = Callable[[str, float], tuple[int, str]]

_USER_AGENT = "SecDogie/2.0 (local-companion; +https://secdogie.com)"
_MAX_BODY_BYTES = 262_144


def _ssl_context() -> ssl.SSLContext:
    """Build a verified HTTPS context, preferring bundled ``certifi`` CA store in frozen binaries."""
    try:
        import certifi  # type: ignore[import-not-found]

        ca = certifi.where()
        if ca:
            return ssl.create_default_context(cafile=ca)
    except Exception:  # noqa: BLE001
        pass
    return ssl.create_default_context()


_WEATHER_MARKERS = (
    "天气", "气温", "温度", "下雨", "下雪", "台风", "空气质量", "冷不冷", "热不热",
    "weather", "forecast", "temperature", "raining", "rain today",
)

_ZH_PREFIXES = (
    "请问", "请", "帮我查一下", "帮我查查", "帮我搜一下", "帮我看看", "查一下", "搜一下",
    "给我讲讲", "给我介绍一下", "给我说说", "给我解释一下", "讲讲", "介绍一下", "说说",
    "解释一下", "科普一下", "告诉我", "你知道", "什么是", "啥是", "什么叫", "为啥", "为什么",
)
_ZH_SUFFIXES = (
    "是什么", "是什么意思", "怎么样", "怎么回事", "有哪些", "好不好", "吗", "呢", "啊", "呀", "吧",
)
_EN_PREFIXES = (
    "please ", "can you ", "could you ", "tell me about ", "explain to me ", "explain ",
    "what is a ", "what is an ", "what is the ", "what is ", "what are ", "who is ",
    "how does ", "how is ", "search for ", "look up ",
)

_CITY_BEFORE_WEATHER = re.compile(
    r"(?:请问|帮我看看|查一下|看看)?\s*([\u4e00-\u9fff]{2,6}?)(?:今天|明天|后天|现在|目前|近期|这周)?(?:的)?(?:天气|气温|温度)"
)
_EN_CITY_WEATHER = re.compile(
    r"(?:weather|forecast|temperature)\s+(?:in|for|at)\s+([A-Za-z][A-Za-z\s\-]{1,32})",
    re.IGNORECASE,
)
_HTML_TAG = re.compile(r"<[^>]+>")
_DDG_SNIPPET = re.compile(r'class="result__snippet"[^>]*>(.*?)</(?:a|div|span)>', re.DOTALL | re.IGNORECASE)
_CHALLENGE_MARKERS = ("captcha", "verify you are human", "anomaly-modal", "bot check", "cloudflare")
_ZH_NON_CITY = frozenset({"今天", "明天", "后天", "现在", "目前", "当地", "本地", "这里", "外面", "近期", "这周", "本周"})


@dataclass(frozen=True)
class WebSnippet:
    title: str
    summary: str
    source: str
    url: str = ""


def _default_fetch(url: str, timeout: float = 3.5) -> tuple[int, str]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": _USER_AGENT,
            "Accept": "application/json, text/html;q=0.9, */*;q=0.1",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_ssl_context()) as resp:  # noqa: S310 - fixed HTTPS public endpoints
            status = int(getattr(resp, "status", 200) or 200)
            raw = resp.read(_MAX_BODY_BYTES)
            return status, raw.decode("utf-8", errors="replace")
    except (urllib.error.URLError, ssl.SSLError, TimeoutError, OSError, ValueError):
        return 0, ""


def extract_query(text: str) -> tuple[str, bool, str]:
    """Return ``(clean_query, is_weather, city_hint)`` from a natural question."""
    raw = (text or "").strip()
    low = raw.lower()
    is_weather = any(m in low for m in _WEATHER_MARKERS)

    city = ""
    if is_weather:
        m_zh = _CITY_BEFORE_WEATHER.search(raw)
        if m_zh:
            cand = m_zh.group(1).strip()
            if cand and cand not in _ZH_NON_CITY:
                city = cand
        if not city:
            m_en = _EN_CITY_WEATHER.search(raw)
            if m_en:
                city = m_en.group(1).strip().rstrip("?.! ")

    q = raw.strip(" \t\r\n?？!！。.,，、\"'“”‘’")
    changed = True
    while changed and q:
        changed = False
        for pref in _ZH_PREFIXES:
            if q.startswith(pref) and len(q) > len(pref):
                q = q[len(pref):].strip(" ，,：:的")
                changed = True
                break
        if changed:
            continue
        q_low = q.lower()
        for pref in _EN_PREFIXES:
            if q_low.startswith(pref) and len(q) > len(pref):
                q = q[len(pref):].strip(" ?.,")
                changed = True
                break
    for suf in _ZH_SUFFIXES:
        if q.endswith(suf) and len(q) > len(suf) + 1:
            q = q[:-len(suf)].strip(" 的?？!！。")
            break
    q = q.strip(" \t\r\n?？!！。.,，") or raw
    return q, is_weather, city


def _trim_summary(text: str, max_chars: int = 320) -> str:
    clean = " ".join(html.unescape(_HTML_TAG.sub(" ", text or "")).split())
    if len(clean) <= max_chars:
        return clean
    cut = clean[:max_chars]
    for sep in ("。", ".", "！", "!", "；", ";"):
        idx = cut.rfind(sep)
        if idx >= max_chars // 2:
            return cut[: idx + 1]
    return cut.rstrip(" ,，、") + "…"


def _fetch_weather(city: str, lang: str, timeout: float, fetch: Fetcher) -> WebSnippet | None:
    loc = urllib.parse.quote(city, safe="") if city else ""
    lang_param = "zh" if lang != "en" else "en"
    url = f"https://wttr.in/{loc}?format=j1&lang={lang_param}"
    status, body = fetch(url, timeout)
    if status != 200 or not body:
        return None
    try:
        data = json.loads(body)
        cur = (data.get("current_condition") or [{}])[0]
        if not cur:
            return None
        temp = cur.get("temp_C", "")
        feels = cur.get("FeelsLikeC", "")
        humidity = cur.get("humidity", "")
        wind = cur.get("windspeedKmph", "")
        desc_list = cur.get("lang_zh") if lang != "en" else cur.get("weatherDesc")
        desc = ""
        if isinstance(desc_list, list) and desc_list and isinstance(desc_list[0], dict):
            desc = str(desc_list[0].get("value") or "").strip()
        if not desc:
            wd = cur.get("weatherDesc") or []
            if isinstance(wd, list) and wd and isinstance(wd[0], dict):
                desc = str(wd[0].get("value") or "").strip()
        area = (data.get("nearest_area") or [{}])[0]
        area_name = ""
        if isinstance(area, dict):
            an = area.get("areaName") or []
            if isinstance(an, list) and an and isinstance(an[0], dict):
                area_name = str(an[0].get("value") or "").strip()
        place = city or area_name or ("当前位置" if lang != "en" else "your location")
        today = (data.get("weather") or [{}])[0]
        lo = today.get("mintempC", "") if isinstance(today, dict) else ""
        hi = today.get("maxtempC", "") if isinstance(today, dict) else ""
        if lang == "en":
            parts = [f"{place}: {desc}, {temp}°C" if desc else f"{place}: {temp}°C"]
            if feels:
                parts.append(f"feels like {feels}°C")
            if lo and hi:
                parts.append(f"today {lo}–{hi}°C")
            if humidity:
                parts.append(f"humidity {humidity}%")
            summary = ", ".join(parts) + "."
        else:
            parts = [f"{place}当前{desc}，气温 {temp}°C" if desc else f"{place}当前气温 {temp}°C"]
            if feels:
                parts.append(f"体感 {feels}°C")
            if lo and hi:
                parts.append(f"今日 {lo}~{hi}°C")
            if humidity:
                parts.append(f"湿度 {humidity}%")
            if wind:
                parts.append(f"风速 {wind} km/h")
            summary = "，".join(parts) + "。"
        return WebSnippet(title=place, summary=summary, source="wttr.in", url=url)
    except (ValueError, KeyError, TypeError, IndexError):
        return None


def _fetch_wikipedia(topic: str, lang: str, timeout: float, fetch: Fetcher) -> WebSnippet | None:
    if not topic:
        return None
    wiki = "en" if lang == "en" else "zh"

    def _summary_for(title: str) -> WebSnippet | None:
        encoded = urllib.parse.quote(title.replace(" ", "_"), safe="")
        url = f"https://{wiki}.wikipedia.org/api/rest_v1/page/summary/{encoded}"
        status, body = fetch(url, timeout)
        if status != 200 or not body:
            return None
        try:
            data = json.loads(body)
        except ValueError:
            return None
        if data.get("type") == "disambiguation":
            return None
        extract = str(data.get("extract") or "").strip()
        if not extract:
            return None
        return WebSnippet(
            title=str(data.get("title") or title),
            summary=_trim_summary(extract),
            source="维基百科" if wiki == "zh" else "Wikipedia",
            url=str((data.get("content_urls") or {}).get("desktop", {}).get("page") or url),
        )

    direct = _summary_for(topic)
    if direct is not None:
        return direct

    search_url = (
        f"https://{wiki}.wikipedia.org/w/api.php?"
        + urllib.parse.urlencode({
            "action": "query",
            "list": "search",
            "srsearch": topic,
            "utf8": "1",
            "format": "json",
            "srlimit": "1",
        })
    )
    status, body = fetch(search_url, timeout)
    if status != 200 or not body:
        return None
    try:
        hits = ((json.loads(body).get("query") or {}).get("search")) or []
        if not hits:
            return None
        top_title = str(hits[0].get("title") or "").strip()
    except (ValueError, KeyError, TypeError):
        return None
    if top_title:
        return _summary_for(top_title)
    return None


def _fetch_duckduckgo(query: str, lang: str, timeout: float, fetch: Fetcher) -> WebSnippet | None:
    if not query:
        return None
    api_url = "https://api.duckduckgo.com/?" + urllib.parse.urlencode({
        "q": query,
        "format": "json",
        "no_html": "1",
        "skip_disambig": "1",
    })
    status, body = fetch(api_url, timeout)
    if status == 200 and body:
        try:
            data = json.loads(body)
            abstract = str(data.get("AbstractText") or data.get("Answer") or "").strip()
            if not abstract:
                for item in data.get("RelatedTopics") or []:
                    if isinstance(item, dict) and item.get("Text"):
                        abstract = str(item["Text"]).strip()
                        break
            if abstract:
                src = str(data.get("AbstractSource") or "DuckDuckGo")
                return WebSnippet(
                    title=str(data.get("Heading") or query),
                    summary=_trim_summary(abstract),
                    source=src,
                    url=str(data.get("AbstractURL") or api_url),
                )
        except (ValueError, TypeError):
            pass

    html_url = "https://html.duckduckgo.com/html/?" + urllib.parse.urlencode({"q": query})
    status, page = fetch(html_url, timeout)
    if status != 200 or not page:
        return None
    low = page.lower()
    if any(m in low for m in _CHALLENGE_MARKERS):
        return None  # Respect anti-bot gates; never attempt to solve or bypass
    for m in _DDG_SNIPPET.finditer(page):
        snippet = _trim_summary(m.group(1))
        if len(snippet) >= 16:
            return WebSnippet(title=query, summary=snippet, source="DuckDuckGo", url=html_url)
    return None


def _fetch_open_meteo(city: str, lang: str, timeout: float, fetch: Fetcher) -> WebSnippet | None:
    """Zero-API-key fallback weather via Open-Meteo geocoding + forecast APIs."""
    if not city:
        return None
    geo_url = "https://geocoding-api.open-meteo.com/v1/search?" + urllib.parse.urlencode({
        "name": city,
        "count": "1",
        "language": "en" if lang == "en" else "zh",
        "format": "json",
    })
    st, body = fetch(geo_url, timeout)
    if st != 200 or not body:
        return None
    try:
        results = (json.loads(body).get("results")) or []
        if not results:
            return None
        first = results[0]
        lat, lon = first["latitude"], first["longitude"]
        place = str(first.get("name") or city)
    except (ValueError, KeyError, TypeError, IndexError):
        return None
    fc_url = "https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode({
        "latitude": f"{lat}",
        "longitude": f"{lon}",
        "current": "temperature_2m,relative_humidity_2m,apparent_temperature,wind_speed_10m",
        "daily": "temperature_2m_min,temperature_2m_max",
        "forecast_days": "1",
        "timezone": "auto",
    })
    st2, body2 = fetch(fc_url, timeout)
    if st2 != 200 or not body2:
        return None
    try:
        d = json.loads(body2)
        cur = d.get("current") or {}
        temp = cur.get("temperature_2m")
        if temp is None:
            return None
        feels = cur.get("apparent_temperature")
        hum = cur.get("relative_humidity_2m")
        wind = cur.get("wind_speed_10m")
        daily = d.get("daily") or {}
        lo = (daily.get("temperature_2m_min") or [None])[0]
        hi = (daily.get("temperature_2m_max") or [None])[0]
        if lang == "en":
            parts = [f"{place}: {temp}°C"]
            if feels is not None:
                parts.append(f"feels like {feels}°C")
            if lo is not None and hi is not None:
                parts.append(f"today {lo}–{hi}°C")
            if hum is not None:
                parts.append(f"humidity {hum}%")
            summary = ", ".join(parts) + "."
        else:
            parts = [f"{place}当前气温 {temp}°C"]
            if feels is not None:
                parts.append(f"体感 {feels}°C")
            if lo is not None and hi is not None:
                parts.append(f"今日 {lo}~{hi}°C")
            if hum is not None:
                parts.append(f"湿度 {hum}%")
            if wind is not None:
                parts.append(f"风速 {wind} km/h")
            summary = "，".join(parts) + "。"
        return WebSnippet(title=place, summary=summary, source="Open-Meteo", url=fc_url)
    except (ValueError, KeyError, TypeError, IndexError):
        return None


def _fetch_baidu_baike(topic: str, timeout: float, fetch: Fetcher) -> WebSnippet | None:
    """Zero-API-key Chinese encyclopedia fallback when Wikipedia is unreachable."""
    if not topic:
        return None
    url = "https://baike.baidu.com/api/openapi/BaikeLemmaCardApi?" + urllib.parse.urlencode({
        "scope": "103",
        "format": "json",
        "appid": "379020",
        "bk_key": topic,
        "bk_length": "400",
    })
    st, body = fetch(url, timeout)
    if st != 200 or not body:
        return None
    try:
        data = json.loads(body)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    abstract = str(data.get("abstract") or data.get("desc") or "").strip()
    if len(abstract) < 12:
        return None
    return WebSnippet(
        title=str(data.get("title") or topic),
        summary=_trim_summary(abstract),
        source="百度百科",
        url=str(data.get("url") or url),
    )


def search_web_summary(
    text: str,
    *,
    lang: str = "zh",
    timeout: float = 3.5,
    fetcher: Fetcher | None = None,
) -> WebSnippet | None:
    """Fetch a lightweight zero-API-key factual summary for a user question."""
    fetch = fetcher or _default_fetch
    query, is_weather, city = extract_query(text)
    if is_weather:
        hit = _fetch_weather(city, lang, timeout, fetch)
        if hit is not None:
            return hit
        if city:
            hit = _fetch_open_meteo(city, lang, timeout, fetch)
            if hit is not None:
                return hit
        return _fetch_duckduckgo(query, lang, timeout, fetch)

    hit = _fetch_wikipedia(query, lang, timeout, fetch)
    if hit is not None:
        return hit
    if lang != "en":
        hit = _fetch_baidu_baike(query, timeout, fetch)
        if hit is not None:
            return hit
    return _fetch_duckduckgo(query, lang, timeout, fetch)


_EXPANSION_PATTERNS = (
    re.compile(r'(?:stands?\s+for|short\s+for|abbreviation\s+(?:of|for)|acronym\s+(?:of|for)|means?)\s+["\'“‘]?([^"\'”’.;!?()]{2,64})', re.IGNORECASE),
    re.compile(r'(?:是|指|意为|意思是|代表)\s*[「『"“]([^」』"”]{2,40})[」』"”]'),
    re.compile(r'[「『"“]([^」』"”]{2,40})[」』"”]\s*(?:的缩写|的简称|拼音首字母)'),
)


def _extract_expansion_phrase(token: str, summary: str) -> str:
    """Pull a concise expansion phrase (e.g. 'what do you mean', '笑死我了') from a web definition."""
    text = _trim_summary(summary, max_chars=240)
    if not text:
        return ""
    tok_low = (token or "").strip().lower()
    for pat in _EXPANSION_PATTERNS:
        m = pat.search(text)
        if m:
            cand = m.group(1).strip(" \t\r\n.,;:!?\"'“”‘’()（）[]【】")
            if cand and cand.lower() != tok_low:
                return cand[:64]
    # Fallback: first clean clause
    for sep in ("。", ".", "；", ";", "—", " - "):
        idx = text.find(sep)
        if 4 <= idx <= 72:
            cand = text[:idx].strip()
            if cand and cand.lower() != tok_low:
                return cand
    return text[:64].strip()


def lookup_shorthand_meaning(
    token: str,
    *,
    lang: str = "zh",
    timeout: float = 3.5,
    fetcher: Fetcher | None = None,
) -> tuple[str, str, str] | None:
    """Zero-API-key online lookup for an unknown abbreviation/slang token (``"<token> meaning"``).

    Returns ``(expansion_phrase, summary_text, source_label)`` or ``None`` if offline / unfound.
    """
    tok = (token or "").strip()
    if not tok:
        return None
    fetch = fetcher or _default_fetch
    query = f"{tok} meaning"

    # 1. DuckDuckGo Instant Answer (fast structured definition for English & internet slang)
    hit = _fetch_duckduckgo(query, lang, timeout, fetch)
    if hit is not None and hit.summary:
        exp = _extract_expansion_phrase(tok, hit.summary)
        if exp:
            return exp, hit.summary, hit.source

    # 2. Wikipedia (try user's language, then English for ASCII acronyms)
    langs = [lang] if lang == "en" else ["zh", "en"]
    for wl in langs:
        for cand_q in (tok, f"{tok} slang"):
            hit = _fetch_wikipedia(cand_q, wl, timeout, fetch)
            if hit is not None and hit.summary:
                exp = _extract_expansion_phrase(tok, hit.summary)
                if exp:
                    return exp, hit.summary, hit.source
    return None


def verify_fuzzy_candidates(
    candidates: list[str] | tuple[str, ...],
    *,
    context_hint: str = "",
    lang: str = "zh",
    timeout: float = 3.5,
    fetcher: Fetcher | None = None,
) -> tuple[str, str, str] | None:
    """Verify Top-3 fuzzy-recall candidates against lightweight zero-key web sources.

    Returns ``(canonical_name, summary, source_label)`` for the first candidate that
    verifies cleanly (preferring hits whose summary overlaps ``context_hint``), or
    ``None`` when offline or unverified.
    """
    fetch = fetcher or _default_fetch
    hint_tokens = {
        tok.lower()
        for tok in re.findall(r"[A-Za-z0-9]{2,}|[\u4e00-\u9fff]{2,}", context_hint or "")
    }
    best: tuple[int, str, str, str] | None = None
    for rank_idx, raw_cand in enumerate(candidates[:3]):
        cand = (raw_cand or "").strip()
        if not cand:
            continue
        hit = _fetch_wikipedia(cand, lang, timeout, fetch)
        if hit is None and lang != "en":
            hit = _fetch_wikipedia(cand, "en", timeout, fetch)
        if hit is None:
            q = f"{cand} {context_hint[:32]}".strip() if context_hint else cand
            hit = _fetch_duckduckgo(q, lang, timeout, fetch)
        if hit is None or not hit.summary:
            continue
        low_sum = f"{hit.title} {hit.summary}".lower()
        overlap = sum(1 for tok in hint_tokens if tok in low_sum)
        score = overlap * 10 - rank_idx
        if best is None or score > best[0]:
            best = (score, cand, hit.summary, hit.source)
            if overlap > 0 and rank_idx == 0:
                break
    if best is None:
        return None
    return best[1], best[2], best[3]


def answer_without_key(
    text: str,
    *,
    kind: str = "ask",
    lang: str = "zh",
    enable_web: bool = True,
    timeout: float = 3.5,
    fetcher: Fetcher | None = None,
    planner: MicroPlanner | None = None,
) -> tuple[str, str]:
    """Produce a natural conversational reply without requiring an external LLM API key.

    Returns ``(reply_text, source)`` where ``source`` is ``"web"`` or ``"local-microplanner"``.
    """
    mp = planner if planner is not None else MicroPlanner()
    query, is_weather, _city = extract_query(text)
    if kind == "ask":
        snippet = search_web_summary(text, lang=lang, timeout=timeout, fetcher=fetcher) if enable_web else None
        if snippet is not None and snippet.summary:
            reply = mp.compose_answer(
                query,
                snippet.summary,
                source_label=snippet.source,
                is_weather=is_weather,
                lang=lang,
            )
            return reply, "web"
        reply = mp.compose_answer(query, "", is_weather=is_weather, lang=lang)
        return reply, "local-microplanner"
    reply = mp.compose_talk(text, kind=kind, lang=lang)
    return reply, "local-microplanner"


__all__ = [
    "Fetcher",
    "WebSnippet",
    "answer_without_key",
    "extract_query",
    "lookup_shorthand_meaning",
    "search_web_summary",
    "verify_fuzzy_candidates",
]
