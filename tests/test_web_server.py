"""Unit tests for ASGI web server (src/ui/server.py).

Tests route registration, SSE streaming, static files, CORS, settings overrides.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest import mock

import pytest
from starlette.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))


@pytest.fixture
def settings():
    from src.config import Settings
    return Settings(web_host="localhost", web_port=8080, web_cors_origin="")


@pytest.fixture(autouse=True)
def _mock_run_agent():
    """Mock run_agent for all tests to prevent hanging on real pipeline execution."""
    with mock.patch("src.ui.server.run_agent") as mr:
        mock_state = {
            "answer": "Mock answer.",
            "citations": [("Title", "https://example.com")],
            "timing": {"answer_generation": 8500.0},
            "search_results": [],
            "search_error": "",
        }
        mr.return_value = mock_state
        yield


@pytest.fixture
def app(settings):
    from src.ui.server import create_app
    app = create_app(settings)
    app.state.settings = settings
    return TestClient(app)


class TestRouteRegistration:
    """All expected routes return 2xx."""

    def test_001_index_returns_html(self, app):
        resp = app.get("/")
        assert resp.status_code == 200
        assert "<!DOCTYPE html>" in resp.text

    def test_002_index_contains_chat_elements(self, app):
        resp = app.get("/")
        assert "query-input" in resp.text
        assert "submit-btn" in resp.text

    def test_003_index_links_static_assets(self, app):
        resp = app.get("/")
        assert "/static/style.css" in resp.text
        assert "/static/app.js" in resp.text


class TestSSEStreaming:
    """SSE frame structure and streaming behavior."""

    def test_011_stream_content_type(self, app):
        resp = app.get("/stream", params={"query": "hello"})
        assert resp.headers.get("content-type", "").startswith("text/event-stream")

    def test_012_stream_no_cache_headers(self, app):
        resp = app.get("/stream", params={"query": "hello"})
        assert resp.headers.get("cache-control") == "no-cache"

    def test_013_stream_sends_done_frame(self, app):
        resp = app.get("/stream", params={"query": "test"})
        lines = resp.text.split("\n")
        data_frames = [l for l in lines if l.startswith("data: ")]
        assert len(data_frames) >= 1
        assert data_frames[-1] == "data: [DONE]"

    def test_014_stream_frames_valid_json(self, app):
        resp = app.get("/stream", params={"query": "hello"})
        lines = resp.text.split("\n")
        for line in lines:
            if line.startswith("data: ") and line[6:].strip() != "[DONE]":
                json.loads(line[6:].strip())  # will raise if invalid

    def test_015_stream_done_has_timing(self, app):
        resp = app.get("/stream", params={"query": "test"})
        lines = resp.text.split("\n")
        for line in lines:
            if line.startswith("data: ") and line[6:].strip() != "[DONE]":
                d = json.loads(line[6:].strip())
                if d.get("done"):
                    assert "timing" in d
                    assert d["timing"]["answer_generation"] == 8500.0

    def test_016_stream_error_frame(self, app):
        # Override the fixture mock for this test only
        with mock.patch("src.ui.server.run_agent", side_effect=Exception("fail")):
            resp = app.get("/stream", params={"query": "err"})
            lines = resp.text.split("\n")
            data_frames = [l for l in lines if l.startswith("data: ")]
            has_err = any(
                "error" in json.loads(l[6:].strip())
                for l in data_frames if l[6:].strip() != "[DONE]"
            )
            assert has_err


class TestSettingsOverrides:
    """Query-param overrides affect Settings (FR-19)."""

    def test_017_override_model(self, app):
        with mock.patch("src.ui.server.run_agent") as mr:
            app.get("/stream", params={"query": "hi", "model": "my-model"})
            assert mr.call_args[0][1].llm_model_name == "my-model"

    def test_018_override_temperature(self, app):
        with mock.patch("src.ui.server.run_agent") as mr:
            app.get("/stream", params={"query": "hi", "temp": "0.5"})
            assert mr.call_args[0][1].llm_temperature == 0.5

    def test_019_override_max_tokens(self, app):
        with mock.patch("src.ui.server.run_agent") as mr:
            app.get("/stream", params={"query": "hi", "maxT": "512"})
            assert mr.call_args[0][1].llm_max_tokens == 512

    def test_020_override_top_k(self, app):
        with mock.patch("src.ui.server.run_agent") as mr:
            app.get("/stream", params={"query": "hi", "topK": "3"})
            assert mr.call_args[0][1].search_top_k == 3

    def test_021_bad_temp_does_not_crash(self, app):
        with mock.patch("src.ui.server.run_agent") as mr:
            resp = app.get("/stream", params={"query": "hi", "temp": "abc"})
            assert resp.status_code == 200
            # Default should be used (no override)
            assert mr.call_args[0][1].llm_temperature == 0.0


class TestEdgeCases:
    """Edge cases and special inputs."""

    def test_022_emoji_in_query(self, app):
        assert app.get("/stream", params={"query": "What is 🧠?"}).status_code == 200

    def test_023_unicode_query(self, app):
        assert app.get("/stream", params={"query": "¿qué es el aprendizaje?"}).status_code == 200

    def test_024_very_long_query(self, app):
        assert app.get("/stream", params={"query": "test " * 500}).status_code == 200

    def test_025_special_url_chars(self, app):
        assert app.get("/stream", params={"query": "c++ vs python"}).status_code == 200


class TestCORS:
    """CORS only enabled when configured."""

    def test_026_cors_disabled(self, settings):
        from src.ui.server import create_app
        app = create_app(settings)
        app.state.settings = settings
        cl = TestClient(app)
        resp = cl.options("/", headers={"Origin": "http://evil.com", "Access-Control-Request-Method": "GET"})
        assert "access-control-allow-origin" not in resp.headers

    def test_027_cors_enabled(self, settings):
        from dataclasses import replace

        from src.ui.server import create_app
        s = replace(settings, web_cors_origin="http://example.com")
        app = create_app(s)
        app.state.settings = s
        cl = TestClient(app)
        resp = cl.options("/", headers={"Origin": "http://example.com", "Access-Control-Request-Method": "GET"})
        assert resp.headers.get("access-control-allow-origin") == "http://example.com"
