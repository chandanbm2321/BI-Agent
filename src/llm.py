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
RATE_LIMIT_WAIT_SECONDS = 20          # free tier: wait for the per-minute limit to reset, once
SERVER_RETRY_WAIT_SECONDS = (2, 6)    # brief pauses before retrying a temporary server error
REQUEST_TIMEOUT_MS = 40_000           # give up on a request that hangs (the slowest normal answer took 16 s)


class LLMError(Exception):
    """Raised when the LLM cannot be reached. The message is safe to show the user."""


def model_name() -> str:
    return os.environ.get("GEMINI_MODEL", "").strip() or DEFAULT_MODEL


def _code_and_text(exc: Exception):
    code = getattr(exc, "code", None)
    return (code if isinstance(code, int) else None), str(exc)


def generate(system_prompt: str, user_prompt: str, json_output: bool = False) -> str:
    """Send one request and return the reply text.

    Temporary problems are retried: a rate limit once (after a wait), and a server error
    such as "model overloaded" (503) up to twice. Anything else fails with a clear message.
    """
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise LLMError("GEMINI_API_KEY is missing. Add it to your .env file and restart the app.")

    client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=REQUEST_TIMEOUT_MS))
    config = types.GenerateContentConfig(
        system_instruction=system_prompt,
        response_mime_type="application/json" if json_output else None,
    )

    rate_limit_retried = False
    server_retries = 0
    while True:
        try:
            reply = client.models.generate_content(model=model_name(), contents=user_prompt, config=config)
            return reply.text or ""
        except Exception as exc:  # the SDK raises several different error types
            code, message = _code_and_text(exc)
            rate_limited = code == 429 or "RESOURCE_EXHAUSTED" in message
            timed_out = "timeout" in type(exc).__name__.lower() or "timed out" in message.lower()
            server_problem = (code is not None and code >= 500) or "UNAVAILABLE" in message or timed_out

            if rate_limited:
                if not rate_limit_retried:
                    rate_limit_retried = True
                    time.sleep(RATE_LIMIT_WAIT_SECONDS)
                    continue
                raise LLMError("The free-tier rate limit was reached. Wait a minute and try again. "
                               "If it keeps happening, you may have used today's request allowance.") from exc
            if server_problem:
                if server_retries < len(SERVER_RETRY_WAIT_SECONDS):
                    time.sleep(SERVER_RETRY_WAIT_SECONDS[server_retries])
                    server_retries += 1
                    continue
                what = "did not answer in time" if timed_out else f"had a temporary problem (error {code or 'unknown'})"
                raise LLMError(f"Google's server {what}. Try again in a moment.") from exc
            if code == 404 or "NOT_FOUND" in message:
                raise LLMError(f"The model '{model_name()}' was not found. Check GEMINI_MODEL in .env.") from exc
            if code in (400, 401, 403) or "API key" in message:
                raise LLMError(f"The request was rejected (error {code or 'unknown'}). "
                               "Check GEMINI_API_KEY in .env.") from exc
            raise LLMError(f"The LLM request failed: {type(exc).__name__}: {message[:200]}") from exc