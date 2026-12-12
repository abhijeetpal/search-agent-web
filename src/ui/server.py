"""ASGI web server for the Material Design Web UI (Phase 3, FR-11).

Provides:
- ``GET /`` — serves the single-page ``index.html``
- ``GET /static/...`` — static assets (style.css, app.js)
- ``POST /query`` — non-streaming JSON query endpoint
- ``POST /stream`` — SSE streaming endpoint (``GET /stream?query=`` kept for compatibility)
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from collections.abc import AsyncGenerator
from dataclasses import replace
from pathlib import Path

from starlette.applications import Starlette
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, StreamingResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from src.agent.graph import run_agent
from src.config import Settings

logger = logging.getLogger(__name__)

# ── Paths ──────────────────────────────────────────────────────────
_HERE = Path(__file__).resolve().parent
_STATIC_DIR = _HERE / "static"


def create_app(settings: Settings) -> Starlette:
    """Build and return a configured Starlette ASGI application.

    Args:
        settings: Application settings (used for CORS, etc.).

    Returns:
        A fully configured ``Starlette`` instance.
    """
    routes = [
        Route("/", endpoint=_handle_index, methods=["GET"]),
        Route("/query", endpoint=_handle_query, methods=["POST"]),
        Route("/stream", endpoint=_handle_stream, methods=["GET", "POST"]),
        Route("/status", endpoint=_handle_status, methods=["GET"]),
        Mount(
            "/static",
            app=StaticFiles(directory=str(_STATIC_DIR)),
            name="static",
        ),
    ]

    app = Starlette(debug=False, routes=routes)

    # ── CORS (only if explicitly configured) ──
    origin = settings.web_cors_origin
    if origin:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=[origin],
            allow_methods=["GET", "POST"],
            allow_headers=["*"],
        )

    return app


# ── Route handlers ─────────────────────────────────────────────────


async def _handle_index(request: Request) -> HTMLResponse:
    """Serve the single-page application."""
    index_path = _STATIC_DIR / "index.html"
    if not index_path.is_file():
        return HTMLResponse(
            "<h1>404 — index.html not found</h1><p>Static assets missing.</p>",
            status_code=404,
        )
    return HTMLResponse(
        index_path.read_text(encoding="utf-8"),
        media_type="text/html",
    )


async def _handle_query(request: Request) -> JSONResponse:
    """Non-streaming query endpoint — returns JSON ``{answer, citations}``.

    Request body: ``{"query": "..."}``
    """
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "Invalid JSON body"}, status_code=400)

    prompt = body.get("query", "")
    if not prompt:
        return JSONResponse({"error": "Missing 'query' field"}, status_code=400)

    try:
        state = run_agent(prompt, request.app.state.settings)
        return JSONResponse(
            {
                "answer": state.get("answer", ""),
                "citations": _citation_payload(state),
            }
        )
    except Exception as exc:
        logger.error("Query failed: %s", exc, exc_info=True)
        return JSONResponse(
            {"error": f"Query processing failed: {exc}"},
            status_code=500,
        )


_MAX_HISTORY_ITEMS = 8
_MAX_HISTORY_CHARS = 600


def _clean_history(raw: object) -> list[dict[str, str]]:
    """Validate client-supplied conversation history (untrusted input)."""
    if not isinstance(raw, list):
        return []
    out: list[dict[str, str]] = []
    for item in raw[-_MAX_HISTORY_ITEMS:]:
        if not isinstance(item, dict):
            continue
        role, content = item.get("role"), item.get("content")
        if role in ("user", "assistant") and isinstance(content, str) and content.strip():
            out.append({"role": role, "content": content.strip()[:_MAX_HISTORY_CHARS]})
    return out


def _settings_for_request(base: Settings, params: dict[str, object]) -> Settings:
    """Apply per-request overrides (FR-19) on top of the base settings."""
    overrides: dict[str, object] = {}

    def num(key: str, name: str, cast: type) -> None:
        value = params.get(key)
        if value in (None, ""):
            return
        try:
            overrides[name] = cast(value)  # type: ignore[call-arg]
        except (TypeError, ValueError):
            pass

    model = params.get("model")
    if isinstance(model, str) and model.strip():
        overrides["llm_model_name"] = model.strip()
    num("temp", "llm_temperature", float)
    num("maxT", "llm_max_tokens", int)
    num("topK", "search_top_k", int)

    if "search_top_k" in overrides:
        overrides["search_top_k"] = max(1, min(10, int(overrides["search_top_k"])))  # type: ignore[arg-type]
    if "llm_max_tokens" in overrides:
        overrides["llm_max_tokens"] = max(16, min(8192, int(overrides["llm_max_tokens"])))  # type: ignore[arg-type]
    if not overrides:
        return base
    return replace(base, **overrides)


def _citation_payload(state: dict) -> list[dict[str, str]]:
    """Citation cards: title + url, plus the snippet of the matching result."""
    snippets = {r.url: r.snippet for r in state.get("search_results", []) or []}
    return [
        {"title": t, "url": u, "snippet": snippets.get(u, "")}
        for t, u in state.get("citations", [])
    ]


async def _handle_stream(request: Request) -> StreamingResponse:
    """SSE streaming endpoint (``POST`` preferred, ``GET`` kept for compatibility).

    ``POST /stream`` takes a JSON body ``{query, model?, temp?, maxT?, topK?,
    history?}`` so the user's question never appears in a URL (and therefore
    never in an access log or browser history - NFR-03).

    Frame protocol (one JSON object per ``data:`` line)::

        {"stage": "...", "label": "..."}      pipeline progress
        {"token": "Hello"}                    answer text delta
        {"done": true, "citations": [...], "grounded": bool, "search_error": "", "timing": {}}
        {"error": "..."}
        [DONE]
    """
    if request.method == "POST":
        try:
            body = await request.json()
        except Exception:
            return JSONResponse({"error": "Invalid JSON body"}, status_code=400)  # type: ignore[return-value]
        if not isinstance(body, dict):
            return JSONResponse({"error": "Invalid JSON body"}, status_code=400)  # type: ignore[return-value]
        params: dict[str, object] = body
        prompt = str(body.get("query", "") or "")
        history = _clean_history(body.get("history"))
    else:
        params = dict(request.query_params)
        prompt = request.query_params.get("query", "")
        history = []

    if not prompt.strip():
        return JSONResponse(  # type: ignore[return-value]
            {"error": "Missing 'query'"}, status_code=400
        )

    settings = _settings_for_request(request.app.state.settings, params)

    async def event_stream() -> AsyncGenerator[str, None]:
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[str | None] = asyncio.Queue()
        cancel = threading.Event()

        def push(payload: dict) -> None:
            """Thread-safe: called from the pipeline's worker thread."""
            loop.call_soon_threadsafe(queue.put_nowait, json.dumps(payload))

        def on_token(token: str) -> None:
            push({"token": token})

        def on_stage(label: str) -> None:
            push({"stage": label, "label": label})

        def pipeline() -> None:
            try:
                kwargs: dict[str, object] = {
                    "on_token": on_token, "on_stage": on_stage, "cancel": cancel,
                }
                if history:
                    kwargs["history"] = history
                state = run_agent(prompt, settings, **kwargs)  # type: ignore[arg-type]
                push({
                    "done": True,
                    "citations": _citation_payload(state),
                    "grounded": bool(state.get("search_results")),
                    "search_error": state.get("search_error", ""),
                    "timing": state.get("timing", {}),
                })
            except Exception as exc:
                logger.error("Stream failed: %s", exc, exc_info=True)
                push({"error": str(exc)})
            finally:
                loop.call_soon_threadsafe(queue.put_nowait, None)

        task = loop.run_in_executor(None, pipeline)
        try:
            while True:
                item = await queue.get()
                if item is None:
                    break
                yield f"data: {item}\n\n"
            yield "data: [DONE]\n\n"
        finally:
            # Browser went away (or we finished): stop any in-flight generation.
            cancel.set()
            if not task.done():
                logger.debug("Stream closed early - cancelling generation")

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


async def _handle_status(request: Request) -> JSONResponse:
    """Health / status check endpoint."""
    return JSONResponse({"status": "ok", "version": "0.1.0"})


# ── Standalone runner ──────────────────────────────────────────────


def start_server(settings: Settings | None = None) -> None:
    """Create and start the ASGI web server (blocking).

    Args:
        settings: Application settings; loaded from defaults if ``None``.
    """
    import uvicorn

    if settings is None:
        from src.config import load_settings

        settings = load_settings()

    from src.net import use_system_trust_store

    use_system_trust_store()
    app = create_app(settings)
    app.state.settings = settings

    # Build the shared infrastructure (caches, clients) once and pre-load the model.
    from src.agent.context import get_app_context

    get_app_context(settings).warm_up()

    logger.info(
        "Starting web UI at http://%s:%d/",
        settings.web_host,
        settings.web_port,
    )
    uvicorn.run(
        app,
        host=settings.web_host,
        port=settings.web_port,
        log_level="info",
        access_log=False,  # access lines contain request targets; keep queries out of logs
    )


if __name__ == "__main__":
    start_server()
