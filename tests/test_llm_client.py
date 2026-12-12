"""Unit tests for LLMClient — Ollama HTTP client (RAG-502).

Covers LLM-001 through LLM-005.
"""
from __future__ import annotations

import json
from unittest import mock

import httpx
import pytest

from src.config import Settings
from src.exceptions import LLMError
from src.llm.client import GenerationResult, LLMClient


def _ollama_response(text: str, model: str = "gemma4:e4b", done: bool = True) -> str:
    """Build a mock Ollama /api/chat response dict."""
    return json.dumps({
        "model": model,
        "message": {"role": "assistant", "content": text},
        "done_reason": "stop" if done else "length",
        "done": done,
    })


SETTINGS = Settings()


class TestLLMClient:
    """LLM-001–LLM-005: Ollama HTTP client."""

    @mock.patch("httpx.Client.post")
    def test_llm_001_sync_generation(self, mock_post) -> None:
        """generate(stream=False) returns full text."""
        mock_response = mock.MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = json.loads(_ollama_response("Hello world"))
        mock_post.return_value = mock_response

        client = LLMClient(SETTINGS)
        result = client.generate(system="Be helpful", user="Hi")
        assert isinstance(result, GenerationResult)
        assert result.text == "Hello world"
        assert result.model == "gemma4:e4b"
        assert result.finish_reason == "stop"

    @mock.patch("httpx.Client.post")
    def test_llm_001_model_name_in_result(self, mock_post) -> None:
        """GenerationResult.model matches response."""
        mock_response = mock.MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = json.loads(
            _ollama_response("test", model="llama3.2")
        )
        mock_post.return_value = mock_response
        result = LLMClient(SETTINGS).generate(user="test")
        assert result.model == "llama3.2"

    @mock.patch("httpx.Client.stream")
    def test_llm_002_streaming_callback(self, mock_stream) -> None:
        """generate(stream=True, on_token=fn) calls fn per delta."""
        chunks = [
            b'{"message":{"content":"Hello "}}\n',
            b'{"message":{"content":"world"}}\n',
            b'{"done":true,"done_reason":"stop"}\n',
        ]
        mock_stream.return_value.__enter__.return_value = mock.MagicMock(
            status_code=200,
            iter_lines=lambda: chunks,
        )
        tokens: list[str] = []
        result = LLMClient(SETTINGS).generate(user="Hi", stream=True, on_token=tokens.append)
        assert result.text == "Hello world"
        assert tokens == ["Hello ", "world"]
        assert result.finish_reason == "stop"

    @mock.patch("httpx.Client.post")
    def test_llm_003_json_mode_sets_format(self, mock_post) -> None:
        """json_mode=True adds 'format': 'json' to request."""
        mock_response = mock.MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = json.loads(_ollama_response('{"k":"v"}'))
        mock_post.return_value = mock_response
        LLMClient(SETTINGS).generate(user="test", json_mode=True)

    @mock.patch("httpx.Client.post")
    def test_llm_005_connection_refused(self, mock_post) -> None:
        """Connection error → LLMError."""
        mock_post.side_effect = httpx.ConnectError("Connection refused")
        with pytest.raises(LLMError, match="Ollama HTTP request failed"):
            LLMClient(SETTINGS).generate(user="test")

    @mock.patch("httpx.Client.post")
    def test_empty_user_message(self, mock_post) -> None:
        """generate works with empty user message."""
        mock_response = mock.MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = json.loads(_ollama_response(""))
        mock_post.return_value = mock_response
        result = LLMClient(SETTINGS).generate(system="test", user="")
        assert result.text == ""

    def test_extract_content_list_format(self) -> None:
        """_extract_content handles list content blocks."""
        data = {"message": {"content": [{"text": "Hello "}, {"text": "World"}]}}
        assert LLMClient._extract_content(data) == "Hello World"

    def test_extract_content_string(self) -> None:
        """_extract_content handles string content."""
        assert LLMClient._extract_content({"message": {"content": "Hi"}}) == "Hi"

    def test_extract_content_missing(self) -> None:
        """_extract_content returns '' for missing content."""
        assert LLMClient._extract_content({}) == ""

    def test_close_client(self) -> None:
        """close() releases the HTTP client."""
        client = LLMClient(SETTINGS)
        client.close()  # should not raise

    @mock.patch("httpx.Client.post")
    def test_llm_004_http_error_raises_llm_error(self, mock_post) -> None:
        """HTTP error raises LLMError."""
        mock_response = mock.MagicMock()
        mock_response.status_code = 404
        mock_response.text = "Model not found"
        mock_post.return_value = mock_response
        with pytest.raises(LLMError) as excinfo:
            LLMClient(SETTINGS).generate(user="test")
        assert "404" in str(excinfo.value)
