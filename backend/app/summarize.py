import json
import os

from .schemas import Summary

SYSTEM = """You are a meeting assistant. Read the transcript and reply with ONLY
valid JSON, no markdown, in exactly this shape:
{"summary": "3-5 sentence summary",
 "action_items": ["who does what, by when if mentioned"],
 "decisions": ["decision that was made"]}
If there are no action items or decisions, use empty lists."""


def _gemini(transcript: str) -> str:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
    response = client.models.generate_content(
        model=os.getenv("GEMINI_MODEL", "models/gemini-3.8-flash"),
        contents=transcript,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM,
            response_mime_type="application/json",  # forces valid JSON output
        ),
    )
    return response.text


def _anthropic(transcript: str) -> str:
    from anthropic import Anthropic

    response = Anthropic().messages.create(
        model=os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5"),
        max_tokens=1000,
        system=SYSTEM,
        messages=[{"role": "user", "content": transcript}],
    )
    return response.content[0].text


PROVIDERS = {"gemini": _gemini, "anthropic": _anthropic}


def summarize(transcript: str) -> Summary:
    provider = os.getenv("LLM_PROVIDER", "gemini")
    text = PROVIDERS[provider](transcript).strip()
    text = text.removeprefix("```json").removesuffix("```").strip()
    return Summary(**json.loads(text))