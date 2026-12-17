import json
import logging
import os

import httpx
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from .schemas import Summary

import time

TIMEOUT_SECONDS = int(os.getenv("LLM_TIMEOUT_SECONDS", "90"))

logger = logging.getLogger("uvicorn.error")

SYSTEM = """You are a meeting assistant. Read the meeting transcript and reply with ONLY
one valid JSON object (not a list, no markdown) in exactly this shape:
{
  "summary": "3-5 sentence summary of the meeting",
  "action_items": [
    {"task": "what must be done", "owner": "person's name or null", "due": "deadline as stated, or null"}
  ],
  "decisions": ["one sentence per decision that was made"]
}
Use exactly these key names. Every action item must have a "task" key.
Every decision must be a plain string. If there are none, use empty lists."""

assert "action_items" in SYSTEM and "task" in SYSTEM, "SYSTEM prompt is missing or still a placeholder"

def _is_transient(exc: BaseException) -> bool:
    """Errors worth retrying: overloaded or rate-limited server, network trouble."""
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    return code in (429, 500, 502, 503, 504) or isinstance(exc, httpx.TransportError)


def _log_retry(state):
    logger.warning("LLM call failed (%s); retry #%s", state.outcome.exception(), state.attempt_number)


with_retries = retry(
    retry=retry_if_exception(_is_transient),
    stop=stop_after_attempt(2),
    wait=wait_exponential(multiplier=2, min=2, max=15),  # waits 2s, 4s, ...
    before_sleep=_log_retry,
    reraise=True,
)


@with_retries
def _gemini_call(model: str, transcript: str) -> str:
    from google import genai
    from google.genai import types

    client = genai.Client(
        api_key=os.getenv("GEMINI_API_KEY"),
        http_options=types.HttpOptions(timeout=TIMEOUT_SECONDS * 1000),  # 30 s, in milliseconds
    )
    response = client.models.generate_content(
        model=model,
        contents=transcript,
        config=types.GenerateContentConfig(
        system_instruction=SYSTEM,
        response_mime_type="application/json",
        response_schema=Summary,
        ),
    )
    return response.text


def _gemini(transcript: str) -> str:
    # GEMINI_MODEL can list several models, tried in order
    models = [m.strip() for m in os.environ["GEMINI_MODEL"].split(",") if m.strip()]
    last_error = None
    for model in models:
        try:
            return _gemini_call(model, transcript)
        except Exception as e:
            if not _is_transient(e):
                raise
            logger.warning("model %s unavailable, trying the next one: %s", model, e)
            last_error = e
    raise last_error


@with_retries
def _anthropic(transcript: str) -> str:
    from anthropic import Anthropic

    response = Anthropic(timeout=30).messages.create(
        model=os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5"),
        max_tokens=1000,
        system=SYSTEM,
        messages=[{"role": "user", "content": transcript}],
    )
    return response.content[0].text


PROVIDERS = {"gemini": _gemini, "anthropic": _anthropic}

def _parse(text: str) -> Summary:
    text = text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise ValueError(f"LLM returned invalid JSON ({e}); starts with: {text[:200]!r}") from e
    if isinstance(data, list):          # some models wrap the object in a list
        data = data[0] if data and isinstance(data[0], dict) else {}
    return Summary.model_validate(data)

def summarize(transcript: str) -> Summary:
    provider = os.getenv("LLM_PROVIDER", "gemini")
    start = time.time()
    text = PROVIDERS[provider](transcript)
    logger.info("LLM answered in %.1fs", time.time() - start)
    try:
        return _parse(text)
    except Exception:
        logger.error("Could not parse LLM output: %r", text[:500])
        raise