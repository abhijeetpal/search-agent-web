"""Tests for the v4 architecture changes: per-request contexts, persistent caches,
thread-safe SSE, privacy, page fetching, DDG hardening, intent fixes."""
from __future__ import annotations

import json
import threading
import time
from unittest import mock

import httpx
import pytest
from starlette.testclient import TestClient

from src.agent.context import AppContext
from src.agent.graph import run_agent
from src.agent.nodes import _cache_key, heuristic_query
from src.config import Settings, load_keyword_config
from src.exceptions import SearchError
from src.intent.keyword_filter import KeywordFilter
from src.llm.client import GenerationResult, LLMClient
from src.search.base import SearchResult
from src.search.chain import FallbackSearch
from src.search.duckduckgo import _clean_url, _is_challenge, _parse_ddg_html
from src.search.fetcher import _is_public_http_url, extract_main_text

SETTINGS = Settings(fetch_pages=0, cache_semantic_threshold=0.0, llm_warmup=False)


class FakeLLM:
    """Stand-in for LLMClient: classifier JSON or an answer echoing the prompt."""

    def __init__(self, delay: float = 0.0) -> None:
        self.delay = delay
        self.calls = 0

    def generate(self, system="", user="", stream=False, json_mode=False,
                 on_token=None, history=None, cancel=None, max_tokens=None):
        self.calls += 1
        if json_mode:
            return GenerationResult(
                '{"needs_search": true, "refined_query": "q", "reason": "r"}', {}, "m", "stop")
        words = ("ANSWER-FOR-" + user.split("User question:")[-1].strip()[:20].replace(" ", "_")).split()
        for w in words:
            if on_token:
                on_token(w)
            time.sleep(self.delay)
        return GenerationResult(" ".join(words) + " [source 1]", {}, "m", "stop")

    def close(self) -> None: ...


class CountingSearch:
    def __init__(self) -> None:
        self.calls = 0

    def search(self, query, top_k=5):
        self.calls += 1
        return [SearchResult("T", "S", "https://example.com/a")]


def make_app(search=None, llm=None) -> AppContext:
    app = AppContext(SETTINGS)
    app.search_provider = search or CountingSearch()
    app.llm = llm or FakeLLM()
    return app


# ── P0.1 / P0.4: shared infrastructure survives across requests ──────────
def test_cache_persists_between_requests() -> None:
    search = CountingSearch()
    app = make_app(search)
    r1 = run_agent("latest news on ai", SETTINGS, app=app)
    r2 = run_agent("Latest  news on AI?", SETTINGS, app=app)  # same normalised key
    assert search.calls == 1
    assert r1["search_results"] and r2["search_results"]


def test_cache_key_is_normalised() -> None:
    assert _cache_key("  Latest   News? ") == _cache_key("latest news")


# ── P0.1: concurrent runs do not share tokens or timings ─────────────────
def test_concurrent_runs_are_isolated() -> None:
    app = make_app(llm=FakeLLM(delay=0.01))
    out: dict[str, list[str]] = {"a": [], "b": []}
    timings: dict[str, dict] = {}

    def go(key: str, prompt: str) -> None:
        state = run_agent(prompt, SETTINGS, on_token=out[key].append, app=app)
        timings[key] = state.get("timing", {})

    ta = threading.Thread(target=go, args=("a", "latest news alpha"))
    tb = threading.Thread(target=go, args=("b", "latest news bravo"))
    ta.start(); tb.start(); ta.join(); tb.join()
    assert "alpha" in " ".join(out["a"]) and "bravo" not in " ".join(out["a"])
    assert "bravo" in " ".join(out["b"]) and "alpha" not in " ".join(out["b"])
    assert timings["a"] is not timings["b"]


# ── P2: real-time keyword hit skips the Stage-2 LLM call (FR-09) ─────────
def test_realtime_hit_skips_classifier() -> None:
    llm = FakeLLM()
    app = make_app(llm=llm)
    state = run_agent("latest news on ai", SETTINGS, app=app)
    assert state["needs_search"] is True
    assert llm.calls == 1  # answer only; no classification call
    assert "llm_classification" not in state.get("timing", {})


def test_parametric_makes_no_search() -> None:
    search = CountingSearch()
    run_agent("what is the capital of france", SETTINGS, app=make_app(search))
    assert search.calls == 0


def test_search_failure_degrades_gracefully() -> None:
    bad = mock.Mock()
    bad.search.side_effect = SearchError("blocked")
    state = run_agent("latest news on ai", SETTINGS, app=make_app(bad))
    assert state["search_error"] == "blocked"
    assert state["answer"]


def test_top_k_is_plumbed() -> None:
    provider = mock.Mock()
    provider.search.return_value = []
    s = Settings(fetch_pages=0, cache_semantic_threshold=0.0, search_top_k=3)
    run_agent("latest news on ai", s, app=make_app(provider))
    assert provider.search.call_args.kwargs["top_k"] == 3


def test_citations_fall_back_to_all_sources() -> None:
    class NoMarkerLLM(FakeLLM):
        def generate(self, **kw):
            if kw.get("json_mode"):
                return super().generate(**kw)
            return GenerationResult("plain answer without markers", {}, "m", "stop")

    state = run_agent("latest news on ai", SETTINGS, app=make_app(llm=NoMarkerLLM()))
    assert state["citations"] == [("T", "https://example.com/a")]


# ── P0.2 / P0.3: SSE bridge, POST body, stage frames ─────────────────────
def _client(run_agent_side_effect):
    from src.ui.server import create_app
    app = create_app(SETTINGS)
    app.state.settings = SETTINGS
    patcher = mock.patch("src.ui.server.run_agent", side_effect=run_agent_side_effect)
    patcher.start()
    return TestClient(app), patcher


def test_post_stream_frames_from_worker_thread() -> None:
    seen = {}

    def fake(prompt, settings, **kw):
        seen["kw"] = kw
        kw["on_stage"]("Searching")
        kw["on_token"]("Hel")
        kw["on_token"]("lo")
        return {"answer": "Hello", "citations": [("T", "https://x.io")],
                "search_results": [SearchResult("T", "snip", "https://x.io")], "timing": {}}

    client, p = _client(fake)
    try:
        resp = client.post("/stream", json={
            "query": "hi", "model": "m1", "topK": 99,
            "history": [{"role": "user", "content": "a"}, {"role": "evil", "content": "x"}]})
    finally:
        p.stop()
    frames = [json.loads(l[6:]) for l in resp.text.splitlines()
              if l.startswith("data: ") and l != "data: [DONE]"]
    assert frames[0]["stage"] == "Searching"
    assert [f["token"] for f in frames if "token" in f] == ["Hel", "lo"]
    done = frames[-1]
    assert done["done"] and done["grounded"] is True
    assert done["citations"][0]["snippet"] == "snip"
    assert seen["kw"]["history"] == [{"role": "user", "content": "a"}]  # invalid role dropped
    assert "cancel" in seen["kw"]


def test_post_stream_settings_override_clamped() -> None:
    captured = {}

    def fake(prompt, settings, **kw):
        captured["s"] = settings
        return {"answer": "", "citations": [], "search_results": []}

    client, p = _client(fake)
    try:
        client.post("/stream", json={"query": "q", "topK": 99, "maxT": 1, "model": "zz"})
    finally:
        p.stop()
    assert captured["s"].search_top_k == 10
    assert captured["s"].llm_max_tokens == 16
    assert captured["s"].llm_model_name == "zz"


def test_post_stream_rejects_bad_input() -> None:
    client, p = _client(lambda *a, **k: {})
    try:
        assert client.post("/stream", content=b"nope").status_code == 400
        assert client.post("/stream", json={"query": "  "}).status_code == 400
    finally:
        p.stop()


def test_access_log_disabled_for_privacy() -> None:
    import inspect

    from src.ui import server
    assert "access_log=False" in inspect.getsource(server.start_server)


# ── LLM client: cancel, history, keep_alive ──────────────────────────────
def _llm_with(handler) -> LLMClient:
    llm = LLMClient(Settings())
    llm._client = httpx.Client(transport=httpx.MockTransport(handler))
    return llm


def test_stream_cancel_stops_early() -> None:
    lines = "\n".join(json.dumps({"message": {"content": f"t{i}"}}) for i in range(50))
    llm = _llm_with(lambda req: httpx.Response(200, text=lines))
    cancel = threading.Event()
    got: list[str] = []

    def on_token(t: str) -> None:
        got.append(t)
        if len(got) == 3:
            cancel.set()

    res = llm.generate(system="s", user="u", stream=True, on_token=on_token, cancel=cancel)
    assert len(got) == 3 and res.finish_reason == "cancelled"


def test_payload_has_history_and_keep_alive() -> None:
    seen = {}

    def handler(req):
        seen["body"] = json.loads(req.content)
        return httpx.Response(200, json={"message": {"content": "ok"}})

    llm = _llm_with(handler)
    llm.generate(system="s", user="u2", history=[
        {"role": "user", "content": "u1"}, {"role": "assistant", "content": "a1"}])
    roles = [m["role"] for m in seen["body"]["messages"]]
    assert roles == ["system", "user", "assistant", "user"]
    assert seen["body"]["keep_alive"] == "30m"


def test_warm_up_never_raises() -> None:
    def boom(req):
        raise httpx.ConnectError("down")
    assert _llm_with(boom).warm_up() is False


# ── DuckDuckGo hardening ────────────────────────────────────────────────
def test_ddg_redirect_urls_decoded() -> None:
    href = "//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fa%3Fb%3D1&amp;rut=abc"
    assert _clean_url(href) == "https://example.com/a?b=1"
    assert _clean_url("https://plain.example/x") == "https://plain.example/x"
    html = f'<a class="result__a" href="{href}">Title</a><a class="result__snippet">Snip</a>'
    assert _parse_ddg_html(html)[0]["url"] == "https://example.com/a?b=1"


def test_ddg_challenge_detected() -> None:
    assert _is_challenge('<div class="anomaly-modal">')
    assert not _is_challenge("<html>results</html>")


def test_fallback_chain() -> None:
    bad = mock.Mock(); bad.search.side_effect = SearchError("x")
    good = mock.Mock(); good.search.return_value = [SearchResult("a", "b", "https://c")]
    assert FallbackSearch([bad, good]).search("q")[0].title == "a"
    with pytest.raises(SearchError):
        FallbackSearch([bad]).search("q")
    empty = mock.Mock(); empty.search.return_value = []
    assert FallbackSearch([bad, empty]).search("q") == []


# ── Page fetcher ─────────────────────────────────────────────────────────
def test_extract_main_text_skips_boilerplate() -> None:
    html = ("<nav><p>Menu menu menu menu menu menu menu menu menu menu menu</p></nav>"
            "<script>var a = 'long script text that should never be included';</script>"
            "<p>The quick brown fox jumps over the lazy dog near the river bank today.</p>"
            "<footer><p>Copyright footer text that is long enough to pass the minimum</p></footer>")
    text = extract_main_text(html, 500)
    assert "quick brown fox" in text and "Menu" not in text and "script" not in text
    assert "Copyright" not in text


def test_extract_respects_limit() -> None:
    html = "".join(f"<p>{'word ' * 20}{i}</p>" for i in range(30))
    assert len(extract_main_text(html, 200)) <= 200


@pytest.mark.parametrize("url,ok", [
    ("https://example.com/x", True), ("http://localhost:8080", False),
    ("http://127.0.0.1/", False), ("http://192.168.1.5/", False),
    ("file:///etc/passwd", False), ("ftp://x.org", False),
])
def test_ssrf_guard(url: str, ok: bool) -> None:
    assert _is_public_http_url(url) is ok


def test_fetcher_enriches_and_survives_failures() -> None:
    from src.search.fetcher import PageFetcher

    def handler(req: httpx.Request) -> httpx.Response:
        if "bad" in req.url.host:
            raise httpx.ConnectError("no")
        return httpx.Response(200, headers={"content-type": "text/html"},
                              text="<p>" + "Useful page content sentence. " * 5 + "</p>")

    f = PageFetcher(top_n=2, timeout=2.0, max_chars=100)
    f._client = httpx.Client(transport=httpx.MockTransport(handler))
    res = f.enrich([SearchResult("a", "s", "https://good.example/1"),
                    SearchResult("b", "s", "https://bad.example/2"),
                    SearchResult("c", "s", "https://third.example/3")])
    assert res[0].content.startswith("Useful page") and len(res[0].content) <= 100
    assert res[1].content == ""          # failure → snippet only
    assert res[2].content == ""          # beyond top_n


# ── Intent detection ─────────────────────────────────────────────────────
@pytest.fixture(scope="module")
def kf() -> KeywordFilter:
    return KeywordFilter(load_keyword_config("config/keyword_filters.yaml"))


@pytest.mark.parametrize("prompt,signal", [
    ("define photosynthesis", "parametric"),
    ("how does the stock market work", "parametric"),
    ("who is the author of Hamlet", "ambiguous"),
    ("what is the stock price of AAPL right now", "realtime"),
    ("stock market today", "realtime"),
    ("latest news on AI", "realtime"),
    ("weather in Pune", "realtime"),
    ("tell me about black holes", "ambiguous"),
    ("what does effervescent mean", "parametric"),
])
def test_keyword_signals(kf: KeywordFilter, prompt: str, signal: str) -> None:
    assert kf.scan(prompt).signal == signal


def test_heuristic_query() -> None:
    q = heuristic_query("Please tell me the latest news on AI?")
    assert q.startswith("the latest news on AI") and q.endswith(str(time.localtime().tm_year))
    assert heuristic_query("weather in pune") == "weather in pune"


def test_followup_goes_through_stage2() -> None:
    llm = FakeLLM()
    app = make_app(llm=llm)
    state = run_agent("and tomorrow weather?", SETTINGS, app=app,
                      history=[{"role": "user", "content": "weather in pune"},
                               {"role": "assistant", "content": "sunny"}])
    assert "llm_classification" in state["timing"] or llm.calls == 2


# ── Semantic-cache lexical guard ─────────────────────────────────────────
def test_semantic_guard_rejects_different_place() -> None:
    from src.cache.semantic_cache import _lexical_overlap
    assert _lexical_overlap("weather pune today", "weather delhi today") < 0.6
    assert _lexical_overlap("latest ai news", "ai latest news") >= 0.6


# ── TLS trust store (corporate proxies) ────────────────────────────────
def test_use_system_trust_store_is_idempotent_and_safe() -> None:
    from src import net
    assert net.use_system_trust_store() is True
    assert net.use_system_trust_store() is True  # second call is a no-op


def test_use_system_trust_store_without_package() -> None:
    import builtins

    from src import net
    real_import = builtins.__import__

    def blocked(name, *a, **k):
        if name == "truststore":
            raise ImportError("no truststore")
        return real_import(name, *a, **k)

    net._done = False
    with mock.patch.object(builtins, "__import__", blocked):
        assert net.use_system_trust_store() is False
    net._done = False


# ── Throttle-aware DuckDuckGo search & answer length cap ───────────────
def test_ddg_retries_on_throttle_then_succeeds() -> None:
    from src.search import duckduckgo as ddg
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(202, text="throttled")
        return httpx.Response(200, text='<a class="result__a" href="https://e.com/x">Title here</a>')

    s = ddg.DuckDuckGoSearch(timeout=2)
    s._client = httpx.Client(transport=httpx.MockTransport(handler))
    with mock.patch.object(ddg, "_RETRY_BACKOFF_SECONDS", (0.0, 0.0)), \
         mock.patch.object(ddg, "_MIN_INTERVAL_SECONDS", 0.0):
        results = s.search("q", 3)
    assert calls["n"] == 3 and results[0].url == "https://e.com/x"


def test_ddg_gives_up_after_persistent_throttle() -> None:
    from src.search import duckduckgo as ddg
    s = ddg.DuckDuckGoSearch(timeout=2)
    s._client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(202)))
    with mock.patch.object(ddg, "_RETRY_BACKOFF_SECONDS", (0.0, 0.0)), \
         mock.patch.object(ddg, "_MIN_INTERVAL_SECONDS", 0.0):
        with pytest.raises(SearchError):
            s.search("q", 3)


def test_ddg_paces_requests() -> None:
    from src.search import duckduckgo as ddg
    ddg._last_request_at = 0.0
    with mock.patch.object(ddg, "_MIN_INTERVAL_SECONDS", 0.2):
        ddg._wait_for_slot()
        t0 = time.monotonic()
        ddg._wait_for_slot()
        assert time.monotonic() - t0 >= 0.15


def test_answer_max_tokens_is_passed_and_capped() -> None:
    seen = {}

    class Capture(FakeLLM):
        def generate(self, **kw):
            if not kw.get("json_mode"):
                seen["max_tokens"] = kw.get("max_tokens")
            return super().generate(**kw)

    s = Settings(fetch_pages=0, cache_semantic_threshold=0.0, llm_max_tokens=4096, answer_max_tokens=400)
    app = AppContext(s)  # same settings as the request, so no per-request LLM client is created
    app.search_provider = CountingSearch()
    app.llm = Capture()
    run_agent("what is the capital of France", s, app=app)
    assert seen["max_tokens"] == 400
