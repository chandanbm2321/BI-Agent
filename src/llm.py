"""The only file that talks to the LLM provider (Gemini free tier).

To switch provider later, change just the generate() function below.
Settings come from the .env file:
    GEMINI_API_KEY   your key from Google AI Studio
    GEMINI_MODEL     for example gemini-3.5-flash-lite
"""
import os
import time
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DEFAULT_MODEL = "gemini-3.5-flash-lite"
RETRY_WAIT_SECONDS = 20


class LLMError(Exception):
    """Raised when the LLM cannot be reached. The message is safe to show the user."""


def model_name() -> str:
    return os.environ.get("GEMINI_MODEL", "").strip() or DEFAULT_MODEL


def generate(system_prompt: str, user_prompt: str, json_output: bool = False) -> str:
    """Send one request and return the reply text."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise LLMError("GEMINI_API_KEY is missing. Add it to your .env file and restart the app.")

    client = genai.Client(api_key=api_key)
    config = types.GenerateContentConfig(
        system_instruction=system_prompt,
        response_mime_type="application/json" if json_output else None,
    )

    for attempt in range(2):
        try:
            reply = client.models.generate_content(model=model_name(), contents=user_prompt, config=config)
            return reply.text or ""
        except Exception as exc:  # the SDK raises several different error types
            message = str(exc)
            rate_limited = "429" in message or "RESOURCE_EXHAUSTED" in message
            if rate_limited and attempt == 0:
                time.sleep(RETRY_WAIT_SECONDS)  # free tier: wait for the per-minute limit to reset
                continue
            if rate_limited:
                raise LLMError("The free-tier rate limit was reached. Wait a minute and try again. "
                               "If it keeps happening, you may have used today's request allowance.") from exc
            if "404" in message or "NOT_FOUND" in message:
                raise LLMError(f"The model '{model_name()}' was not found. Check GEMINI_MODEL in .env.") from exc
            if "API key" in message or "403" in message or "400" in message:
                raise LLMError("The API key was rejected. Check GEMINI_API_KEY in .env.") from exc
            raise LLMError(f"The LLM request failed: {type(exc).__name__}: {message[:200]}") from exc
    raise LLMError("The LLM request failed.")
