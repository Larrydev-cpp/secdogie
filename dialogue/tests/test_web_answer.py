"""Tests for zero-API-key lightweight web search & MicroPlanner reply synthesis."""
from __future__ import annotations

import json
import urllib.parse

from secdogie_dialogue.microplanner import MicroPlanner, is_dead_end, resolve_clarify_choice
from secdogie_dialogue.web_answer import answer_without_key, extract_query, search_web_summary


def test_extract_query_handles_weather_and_knowledge_questions():
    q, is_w, city = extract_query("今天天气怎么样")
    assert is_w is True and city == ""

    q, is_w, city = extract_query("北京今天天气怎么样？")
    assert is_w is True and city == "北京"

    q, is_w, city = extract_query("What is the weather in Tokyo?")
    assert is_w is True and city == "Tokyo"

    q, is_w, city = extract_query("给我讲讲黑洞")
    assert is_w is False and city == "" and q == "黑洞"

    q, is_w, city = extract_query("What is a black hole?")
    assert is_w is False and city == "" and q.lower() == "black hole"


def test_answer_without_key_weather_via_wttr():
    seen_urls: list[str] = []

    def fake_fetch(url: str, timeout: float) -> tuple[int, str]:
        seen_urls.append(url)
        if "wttr.in" in url:
            payload = {
                "current_condition": [{
                    "temp_C": "22",
                    "FeelsLikeC": "21",
                    "humidity": "45",
                    "windspeedKmph": "12",
                    "lang_zh": [{"value": "晴"}],
                    "weatherDesc": [{"value": "Sunny"}],
                }],
                "nearest_area": [{"areaName": [{"value": "Shanghai"}]}],
                "weather": [{"mintempC": "16", "maxtempC": "24"}],
            }
            return 200, json.dumps(payload, ensure_ascii=False)
        return 404, ""

    reply, src = answer_without_key("今天天气怎么样", kind="ask", lang="zh", fetcher=fake_fetch)
    assert src == "web"
    assert "22°C" in reply and "晴" in reply
    assert "我读到的" not in reply and not is_dead_end(reply)
    assert any("wttr.in" in u for u in seen_urls)

    reply_bj, src_bj = answer_without_key("北京今天天气怎么样", kind="ask", lang="zh", fetcher=fake_fetch)
    assert src_bj == "web" and "北京" in reply_bj and "22°C" in reply_bj


def test_answer_without_key_wikipedia_direct_and_search_fallback():
    def direct_wiki(url: str, timeout: float) -> tuple[int, str]:
        if "zh.wikipedia.org/api/rest_v1/page/summary/" in url:
            return 200, json.dumps({
                "title": "黑洞",
                "type": "standard",
                "extract": "黑洞是时空展现出极强引力，以至于连光也无法逃逸的区域。",
                "content_urls": {"desktop": {"page": "https://zh.wikipedia.org/wiki/黑洞"}},
            }, ensure_ascii=False)
        return 404, ""

    reply, src = answer_without_key("给我讲讲黑洞", kind="ask", lang="zh", fetcher=direct_wiki)
    assert src == "web"
    assert "黑洞" in reply and "引力" in reply and "维基百科" in reply
    assert "我读到的" not in reply and not is_dead_end(reply)

    calls: list[str] = []

    def search_then_summary(url: str, timeout: float) -> tuple[int, str]:
        calls.append(url)
        if "api/rest_v1/page/summary/" in url:
            if url.endswith("/" + urllib.parse.quote("量子纠缠", safe="")):
                return 200, json.dumps({
                    "title": "量子纠缠",
                    "type": "standard",
                    "extract": "量子纠缠是多个粒子在量子态上彼此关联的现象。",
                }, ensure_ascii=False)
            return 404, ""
        if "w/api.php" in url:
            return 200, json.dumps({"query": {"search": [{"title": "量子纠缠"}]}}, ensure_ascii=False)
        return 404, ""

    reply2, src2 = answer_without_key("科普一下量子纠缠原理", kind="ask", lang="zh", fetcher=search_then_summary)
    assert src2 == "web" and "量子纠缠" in reply2
    assert any("w/api.php" in u for u in calls)


def test_answer_without_key_duckduckgo_fallback_and_antibot_backoff():
    def ddg_api(url: str, timeout: float) -> tuple[int, str]:
        if "api.duckduckgo.com" in url:
            return 200, json.dumps({
                "Heading": "Ed25519",
                "AbstractText": "Ed25519 is an Edwards-curve digital signature algorithm using SHA-512 and Curve25519.",
                "AbstractSource": "Wikipedia",
            })
        return 404, ""

    hit = search_web_summary("what is Ed25519?", lang="en", fetcher=ddg_api)
    assert hit is not None and "Curve25519" in hit.summary

    def ddg_html_ok(url: str, timeout: float) -> tuple[int, str]:
        if "html.duckduckgo.com" in url:
            return 200, '<div class="result"><a class="result__snippet">Black holes form when massive stars collapse under gravity.</a></div>'
        return 404, ""

    hit_html = search_web_summary("what is a black hole?", lang="en", fetcher=ddg_html_ok)
    assert hit_html is not None and "massive stars" in hit_html.summary

    def ddg_challenge(url: str, timeout: float) -> tuple[int, str]:
        if "html.duckduckgo.com" in url:
            return 200, "<html><body>Please complete the CAPTCHA to verify you are human.</body></html>"
        return 404, ""

    assert search_web_summary("black hole", lang="en", fetcher=ddg_challenge) is None


def test_answer_without_key_offline_and_chat_are_never_dead_end():
    called = []

    def offline(url: str, timeout: float) -> tuple[int, str]:
        called.append(url)
        return 0, ""

    reply_w, src_w = answer_without_key("今天天气怎么样", kind="ask", lang="zh", fetcher=offline)
    assert src_w == "local-microplanner"
    assert "天气" in reply_w and "我读到的" not in reply_w and not is_dead_end(reply_w)

    reply_k, src_k = answer_without_key("给我讲讲黑洞", kind="ask", lang="zh", fetcher=offline)
    assert src_k == "local-microplanner"
    assert "黑洞" in reply_k and "我读到的" not in reply_k and not is_dead_end(reply_k)

    called.clear()
    reply_chat, src_chat = answer_without_key("早上好呀", kind="chat", lang="zh", fetcher=offline)
    assert src_chat == "local-microplanner"
    assert called == []  # casual chat never fires web search
    assert not is_dead_end(reply_chat) and "我读到的" not in reply_chat


def test_resolve_clarify_choice_maps_microplanner_labels_to_cortex_answers():
    planner = MicroPlanner()
    planned_zh = planner.plan_clarify(unsure=("kind",), lang="zh")
    assert [resolve_clarify_choice("kind", opt) for opt in planned_zh.option_labels] == ["ask", "task", "drop"]

    planned_en = planner.plan_clarify(unsure=("kind",), lang="en")
    assert [resolve_clarify_choice("kind", opt) for opt in planned_en.option_labels] == ["ask", "task", "drop"]

    planned_clear = planner.plan_clarify(unsure=("clear",), lang="zh")
    assert [resolve_clarify_choice("clear", opt) for opt in planned_clear.option_labels] == ["yes", "no", "drop"]


def test_lookup_shorthand_meaning_and_microplanner_shorthand_replies():
    from secdogie_dialogue.web_answer import lookup_shorthand_meaning

    def ddg_meaning(url: str, timeout: float) -> tuple[int, str]:
        if "api.duckduckgo.com" in url:
            return 200, json.dumps({
                "Heading": "IYKYK",
                "AbstractText": "IYKYK stands for 'if you know you know', an internet slang acronym.",
                "AbstractSource": "Wiktionary",
            })
        return 404, ""

    got = lookup_shorthand_meaning("IYKYK", lang="zh", fetcher=ddg_meaning)
    assert got is not None
    expansion, summary, src = got
    assert expansion.lower() == "if you know you know" and src == "Wiktionary"

    def zh_wiki_meaning(url: str, timeout: float) -> tuple[int, str]:
        if "zh.wikipedia.org/api/rest_v1/page/summary/" in url:
            return 200, json.dumps({
                "title": "XSWL",
                "type": "standard",
                "extract": "XSWL是「笑死我了」的拼音首字母缩写，常用于网络聊天。",
            }, ensure_ascii=False)
        return 404, ""

    got_zh = lookup_shorthand_meaning("XSWL", lang="zh", fetcher=zh_wiki_meaning)
    assert got_zh is not None and got_zh[0] == "笑死我了"

    assert lookup_shorthand_meaning("NOPE", fetcher=lambda _u, _t: (0, "")) is None

    mp = MicroPlanner()
    ask = mp.ask_unknown_shorthand("XSWL", lang="zh")
    assert "XSWL" in ask and "记住" in ask
    clar = mp.explain_previous_turn("黑洞是光无法逃逸的天体。", last_user_text="给我讲讲黑洞", lang="zh")
    assert "黑洞" in clar and "光无法逃逸" in clar
    assert not is_dead_end(mp.respond_discourse_intent("uncertain", active_goal="整理桌面", lang="zh"))
    assert "确认" in mp.respond_discourse_intent("confirm", active_goal="整理桌面", lang="zh")
    assert "取消" in mp.respond_discourse_intent("cancel", active_goal="整理桌面", lang="zh")


def test_open_meteo_and_baidu_baike_fallbacks():
    def meteo_only(url: str, timeout: float) -> tuple[int, str]:
        if "geocoding-api.open-meteo.com" in url:
            return 200, json.dumps({"results": [{"name": "北京", "latitude": 39.9, "longitude": 116.4}]}, ensure_ascii=False)
        if "api.open-meteo.com" in url:
            return 200, json.dumps({
                "current": {"temperature_2m": 15.2, "apparent_temperature": 14.0, "relative_humidity_2m": 38, "wind_speed_10m": 9.5},
                "daily": {"temperature_2m_min": [7.0], "temperature_2m_max": [18.5]},
            })
        return 0, ""

    reply, src = answer_without_key("北京今天天气怎么样", kind="ask", lang="zh", fetcher=meteo_only)
    assert src == "web" and "北京" in reply and "15.2°C" in reply and "Open-Meteo" in reply

    def baike_only(url: str, timeout: float) -> tuple[int, str]:
        if "baike.baidu.com" in url:
            return 200, json.dumps({
                "title": "量子计算",
                "abstract": "量子计算是一种遵循量子力学规律调控量子信息单元进行计算的新型计算模式。",
            }, ensure_ascii=False)
        return 0, ""

    hit = search_web_summary("什么是量子计算", lang="zh", fetcher=baike_only)
    assert hit is not None and hit.source == "百度百科" and "量子力学" in hit.summary


def test_classify_talk_reply_and_common_short_words():
    from secdogie_dialogue.microplanner import is_common_short_word

    for tok in ("hi", "yo", "gm", "gn", "bye", "thanks", "test", "ping", "测试"):
        assert is_common_short_word(tok) is True
    assert is_common_short_word("XSWL") is False
    assert is_common_short_word("Higgsfield") is False

    mp = MicroPlanner()
    assert "Hi" in mp.compose_talk("hi", kind="chat", lang="en")
    assert "welcome" in mp.compose_talk("thanks", kind="chat", lang="en").lower()
    assert "不客气" in mp.compose_talk("谢谢", kind="chat", lang="zh")
    assert "晚安" in mp.compose_talk("晚安", kind="chat", lang="zh")
    assert "早安" in mp.compose_talk("早安", kind="chat", lang="zh")
    assert "SecDogie" in mp.compose_talk("你是谁", kind="chat", lang="zh")
    pb = mp.compose_talk("你有病吗", kind="chat", lang="zh")
    assert "抱歉" in pb or "不对" in pb
    assert "我在呢" not in pb
