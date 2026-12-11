"""Request handling: native Runpod input, OpenAI passthrough, generic proxy."""

import json
import logging

import aiohttp

from src import config

logger = logging.getLogger("worker-tokenspeed")

# Routes that are GETs on the TokenSpeed server.
_GET_ROUTES = {"/v1/models", "/readiness", "/model_info", "/v1/loads"}

_session: aiohttp.ClientSession | None = None


async def _get_session() -> aiohttp.ClientSession:
    global _session
    if _session is None or _session.closed:
        # No total timeout: generation requests can legitimately run for minutes.
        _session = aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=None, connect=10)
        )
    return _session


def _resolve_request(job_input: dict) -> tuple[str, str, dict | None, bool]:
    """Map a job input onto (route, method, body, is_openai_passthrough)."""
    if "openai_route" in job_input or "openai_input" in job_input:
        route = job_input.get("openai_route") or "/v1/chat/completions"
        body = job_input.get("openai_input")
        method = "GET" if route in _GET_ROUTES else "POST"
        return route, method, body, True

    if "route" in job_input:
        route = job_input["route"]
        method = job_input.get("method", "GET" if route in _GET_ROUTES else "POST").upper()
        return route, method, job_input.get("body"), True

    if "messages" in job_input:
        body = {"messages": job_input["messages"], **job_input.get("sampling_params", {})}
        if job_input.get("stream"):
            body["stream"] = True
        return "/v1/chat/completions", "POST", body, False

    if "prompt" in job_input:
        body = {"prompt": job_input["prompt"], **job_input.get("sampling_params", {})}
        if job_input.get("stream"):
            body["stream"] = True
        return "/v1/completions", "POST", body, False

    raise ValueError(
        "Unrecognized input. Provide 'messages' or 'prompt' (native), "
        "'openai_route'/'openai_input' (OpenAI passthrough), or "
        "'route'/'method'/'body' (generic proxy)."
    )


async def _iter_sse_events(resp):
    """Yield decoded `data:` payload strings from an SSE response."""
    buffer = ""
    async for chunk in resp.content.iter_any():
        buffer += chunk.decode("utf-8", errors="replace")
        while "\n\n" in buffer:
            event, buffer = buffer.split("\n\n", 1)
            for line in event.splitlines():
                if line.startswith("data:"):
                    yield line[len("data:"):].strip()


async def handler(job):
    """Async generator handler for runpod.serverless."""
    job_input = job.get("input") or {}

    try:
        route, method, body, is_passthrough = _resolve_request(job_input)
    except ValueError as err:
        yield {"error": str(err)}
        return

    if isinstance(body, dict) and method == "POST" and route.startswith("/v1/") and "model" not in body:
        body["model"] = config.SERVED_MODEL_NAME

    wants_stream = isinstance(body, dict) and body.get("stream") is True
    session = await _get_session()

    try:
        async with session.request(
            method,
            f"{config.SERVER_URL}{route}",
            json=body if body is not None else None,
        ) as resp:
            if resp.status >= 400:
                detail = await resp.text()
                yield {"error": f"TokenSpeed returned HTTP {resp.status} for {route}: {detail}"}
                return

            if not wants_stream:
                yield await resp.json(content_type=None)
                return

            if is_passthrough and config.RAW_OPENAI_OUTPUT:
                # Raw SSE passthrough: the Runpod OpenAI proxy relays these verbatim.
                async for chunk in resp.content.iter_any():
                    yield chunk.decode("utf-8", errors="replace")
                return

            async for data in _iter_sse_events(resp):
                if data == "[DONE]":
                    continue
                try:
                    yield json.loads(data)
                except json.JSONDecodeError:
                    yield {"data": data}
    except aiohttp.ClientError as err:
        logger.exception("request to tokenspeed server failed")
        yield {"error": f"Request to TokenSpeed server failed: {err}"}
