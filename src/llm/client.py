"""Ollama HTTP client.

Provides ``LLMClient`` — a synchronous wrapper around the Ollama
``/api/chat`` endpoint.  Supports streaming, JSON-mode output, and
raises ``LLMError`` on any transport or API error.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx

from src.config import Settings
from src.exceptions import LLMError


@dataclass(frozen=True)
class GenerationResult:
    """The structured result of an LLM generation call.

    Attributes:
        text:         The final assembled text (all content delta chunks).
        raw:          The raw API response payload (for debugging / logging).
        model:        The model name that generated the response.
        finish_reason: Reason the generation stopped (e.g. ``"stop"``,
                       ``"length"``, ``"done"``).
    """

    text: str
    raw: Any
    model: str
    finish_reason: str


# ── Default system message used when no system prompt is provided ──
_DEFAULT_SYSTEM = "You are a helpful AI assistant."


class LLMClient:
    """Synchronous client for a local Ollama instance.

    Args:
        settings: Application settings providing URL, model, temperature, etc.
    """

    def __init__(self, settings: Settings) -> None:
        self._base_url = settings.ollama_base_url.rstrip("/")
        self._model = settings.llm_model_name
        self._temperature = settings.llm_temperature
        self._max_tokens = settings.llm_max_tokens
        self._num_ctx = getattr(settings, "llm_num_ctx", 4096)
        self._keep_alive = getattr(settings, "llm_keep_alive", "")
        self._think = bool(getattr(settings, "llm_think", False))
        self._client = httpx.Client(timeout=httpx.Timeout(120.0))

    # ── Public API ─────────────────────────────────────────────────

    def generate(
        self,
        system: str = _DEFAULT_SYSTEM,
        user: str = "",
        *,
        stream: bool = False,
        json_mode: bool = False,
        on_token: Callable[[str], None] | None = None,
        history: list[dict[str, str]] | None = None,
        cancel: threading.Event | None = None,
        max_tokens: int | None = None,
    ) -> GenerationResult:
        """Send a chat request to Ollama and return the generated result.

        Args:
            system:   System prompt (default: generic assistant).
            user:     User / human message content.
            stream:   When True, tokens are yielded to *on_token* as they
                      arrive and the response is still assembled.
            json_mode: When True, sets ``"format": "json"`` on the request
                      so Ollama constrains output to valid JSON.
            on_token: Callback invoked with each token delta string during
                      streaming.  Ignored when ``stream=False``.
            history:  Prior ``{"role", "content"}`` turns inserted between
                      the system prompt and *user* (follow-up support).
            cancel:   When set during streaming, generation stops early
                      (client disconnected).
            max_tokens: Per-call cap on generated tokens (overrides the
                      configured default; used to keep classification short).

        Returns:
            A ``GenerationResult`` with the assembled text.

        Raises:
            LLMError: On connection error, HTTP non-200, or missing model.
        """
        payload = self._build_payload(system, user, stream, json_mode, history)
        if max_tokens is not None:
            payload["options"]["num_predict"] = max_tokens

        try:
            if stream:
                return self._generate_stream(payload, on_token, cancel)
            return self._generate_sync(payload)
        except httpx.HTTPError as exc:
            raise LLMError(f"Ollama HTTP request failed: {exc}") from exc
# ── Payload builder ─────────────────────────────────────────────

    def _build_payload(
        self,
        system: str,
        user: str,
        stream: bool,
        json_mode: bool,
        history: list[dict[str, str]] | None = None,
    ) -> dict[str, Any]:
        """Build the request body for ``/api/chat``."""
        messages: list[dict[str, str]] = [
            {"role": "system", "content": system},
        ]
        for turn in history or []:
            if turn.get("role") in ("user", "assistant") and turn.get("content"):
                messages.append({"role": turn["role"], "content": turn["content"]})
        if user:
            messages.append({"role": "user", "content": user})

        payload: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "stream": stream,
            "options": {
                "temperature": self._temperature,
                "num_predict": self._max_tokens,
                "num_ctx": self._num_ctx,
            },
        }

        if json_mode:
            payload["format"] = "json"
        if self._keep_alive:
            payload["keep_alive"] = self._keep_alive
        # Reasoning models (e.g. gemma4, qwen3) otherwise spend most of the
        # latency budget on hidden "thinking" tokens before the first answer token.
        payload["think"] = self._think

        return payload

    def warm_up(self) -> bool:
        """Ask Ollama to load the model into memory (no generation).

        Returns ``True`` on success.  Never raises — warm-up is best effort.
        """
        body: dict[str, Any] = {"model": self._model}
        if self._keep_alive:
            body["keep_alive"] = self._keep_alive
        try:
            resp = self._client.post(f"{self._base_url}/api/chat", json=body)
            return resp.status_code == 200
        except httpx.HTTPError:
            return False

    # ── Synchronous generation ──────────────────────────────────────

    def _generate_sync(self, payload: dict[str, Any]) -> GenerationResult:
        """Non-streaming POST to ``/api/chat``."""
        resp = self._client.post(
            f"{self._base_url}/api/chat",
            json=payload,
        )
        if resp.status_code != 200:
            raise LLMError(
                f"Ollama returned HTTP {resp.status_code}: {resp.text[:500]}",
            )

        data = resp.json()
        text = self._extract_content(data)
        model = data.get("model", self._model)
        finish_reason = data.get("done_reason", "stop")

        return GenerationResult(
            text=text,
            raw=data,
            model=model,
            finish_reason=finish_reason,
        )

    # ── Streaming generation ────────────────────────────────────────

    def _generate_stream(
        self,
        payload: dict[str, Any],
        on_token: Callable[[str], None] | None,
        cancel: threading.Event | None = None,
    ) -> GenerationResult:
        """Streaming POST to ``/api/chat``; yield tokens via *on_token*."""
        chunks: list[str] = []
        final_model = self._model
        finish_reason = "stop"

        with self._client.stream(
            "POST",
            f"{self._base_url}/api/chat",
            json=payload,
        ) as resp:
            if resp.status_code != 200:
                raise LLMError(
                    f"Ollama returned HTTP {resp.status_code} during stream",
                )

            for line in resp.iter_lines():
                if cancel is not None and cancel.is_set():
                    finish_reason = "cancelled"
                    break
                if not line:
                    continue
                try:
                    chunk = json.loads(line)
                except json.JSONDecodeError:
                    continue

                if "message" in chunk and "content" in chunk["message"]:
                    delta = chunk["message"]["content"]
                    if delta:
                        chunks.append(delta)
                        if on_token is not None:
                            on_token(delta)

                if chunk.get("done"):
                    finish_reason = chunk.get("done_reason", "stop") or "stop"
                    final_model = chunk.get("model", final_model)
                    break

        return GenerationResult(
            text="".join(chunks),
            raw=chunks,
            model=final_model,
            finish_reason=finish_reason,
        )

    # ── Response content extraction ─────────────────────────────────

    @staticmethod
    def _extract_content(data: dict[str, Any]) -> str:
        """Extract the message content from an Ollama response dict."""
        message = data.get("message", {})
        content = message.get("content", "")
        if isinstance(content, str):
            return content
        # Some Ollama versions return a list of content blocks
        if isinstance(content, list):
            parts: list[str] = []
            for block in content:
                if isinstance(block, dict):
                    parts.append(block.get("text", ""))
                else:
                    parts.append(str(block))
            return "".join(parts)
        return str(content)

    def close(self) -> None:
        """Close the underlying HTTP client (releases connections)."""
        self._client.close()
