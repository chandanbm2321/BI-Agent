"""The only file that talks to the LLM provider (Gemini free tier).

To switch provider later, change just the functions below.
Settings come from the .env file:
    GEMINI_API_KEY          your key from Google AI Studio
    GEMINI_MODEL            for example gemini-3.5-flash-lite
    GEMINI_EMBEDDING_MODEL  for example gemini-embedding-001
"""
import math
import os
import re
import time
from pathlib import Path
from typing import Callable, TypeVar

from dotenv import load_dotenv
from google import genai
from google.genai import types

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DEFAULT_MODEL = "gemini-3.5-flash-lite"
DEFAULT_EMBEDDING_MODEL = "gemini-embedding-001"
EMBEDDING_DIMENSIONS = 768
EMBED_BATCH_SIZE = 100                # Gemini batch embed limit per request (each item counts toward 100/min free tier)
RATE_LIMIT_WAIT_SECONDS = 20          # fallback wait when the API response does not include retryDelay
SERVER_RETRY_WAIT_SECONDS = (2, 6)    # brief pauses before retrying a temporary server error
REQUEST_TIMEOUT_MS = 40_000           # give up on a request that hangs (the slowest normal answer took 16 s)

T = TypeVar("T")


class LLMError(Exception):
    """Raised when the LLM cannot be reached. The message is safe to show the user."""


def model_name() -> str:
    return os.environ.get("GEMINI_MODEL", "").strip() or DEFAULT_MODEL


def embedding_model_name() -> str:
    return os.environ.get("GEMINI_EMBEDDING_MODEL", "").strip() or DEFAULT_EMBEDDING_MODEL


def _code_and_text(exc: Exception):
    code = getattr(exc, "code", None)
    return (code if isinstance(code, int) else None), str(exc)


def _parse_retry_delay(message: str) -> float | None:
    """Extract Gemini's suggested retry wait (seconds) from a 429 error message, if present."""
    match = re.search(r"retry in ([0-9.]+)s", message, re.IGNORECASE)
    if not match:
        match = re.search(r"""['"]retryDelay['"]\s*:\s*['"]([0-9.]+)s['"]""", message, re.IGNORECASE)
    if match:
        try:
            return math.ceil(float(match.group(1))) + 2
        except ValueError:
            return None
    return None


def _get_client() -> genai.Client:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise LLMError("GEMINI_API_KEY is missing. Add it to your .env file and restart the app.")
    return genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=REQUEST_TIMEOUT_MS))


def _call_with_retry(
    fn: Callable[[], T],
    *,
    model: str,
    env_var: str,
    max_rate_limit_retries: int = 1,
) -> T:
    """Run one Gemini API call with shared free-tier rate-limit and server-error retries."""
    rate_limit_retries = 0
    server_retries = 0
    while True:
        try:
            return fn()
        except Exception as exc:  # the SDK raises several different error types
            code, message = _code_and_text(exc)
            rate_limited = code == 429 or "RESOURCE_EXHAUSTED" in message
            timed_out = "timeout" in type(exc).__name__.lower() or "timed out" in message.lower()
            network_problem = (
                "connecterror" in type(exc).__name__.lower()
                or "getaddrinfo" in message.lower()
                or "connection reset" in message.lower()
                or "network" in type(exc).__name__.lower()
            )
            server_problem = (code is not None and code >= 500) or "UNAVAILABLE" in message or timed_out or network_problem

            if rate_limited:
                is_daily = "per day" in message.lower() or "perday" in message.lower()
                if not is_daily and rate_limit_retries < max_rate_limit_retries:
                    rate_limit_retries += 1
                    wait = min(_parse_retry_delay(message) or RATE_LIMIT_WAIT_SECONDS, 90)
                    time.sleep(wait)
                    continue
                raise LLMError("The free-tier rate limit was reached. Wait a minute and try again. "
                               "If it keeps happening, you may have used today's request allowance.") from exc
            if server_problem:
                if server_retries < len(SERVER_RETRY_WAIT_SECONDS):
                    time.sleep(SERVER_RETRY_WAIT_SECONDS[server_retries])
                    server_retries += 1
                    continue
                if network_problem:
                    raise LLMError("Could not reach Google's server (temporary internet/DNS error). Check your connection and try again.") from exc
                what = "did not answer in time" if timed_out else f"had a temporary problem (error {code or 'unknown'})"
                raise LLMError(f"Google's server {what}. Try again in a moment.") from exc
            if code == 404 or "NOT_FOUND" in message:
                raise LLMError(f"The model '{model}' was not found. Check {env_var} in .env.") from exc
            if code in (400, 401, 403) or "API key" in message:
                raise LLMError(f"The request was rejected (error {code or 'unknown'}). "
                               "Check GEMINI_API_KEY in .env.") from exc
            raise LLMError(f"The LLM request failed: {type(exc).__name__}: {message[:200]}") from exc


def generate(system_prompt: str, user_prompt: str, json_output: bool = False) -> str:
    """Send one text-generation request and return the reply text.

    Temporary problems are retried: a rate limit once (after a wait), and a server error
    such as "model overloaded" (503) up to twice. Anything else fails with a clear message.
    """
    client = _get_client()
    model = model_name()
    config = types.GenerateContentConfig(
        system_instruction=system_prompt,
        response_mime_type="application/json" if json_output else None,
    )
    reply = _call_with_retry(
        lambda: client.models.generate_content(model=model, contents=user_prompt, config=config),
        model=model,
        env_var="GEMINI_MODEL",
    )
    return reply.text or ""


def embed_texts(
    texts: list[str],
    *,
    task_type: str = "RETRIEVAL_DOCUMENT",
    output_dimensionality: int = EMBEDDING_DIMENSIONS,
    batch_size: int = EMBED_BATCH_SIZE,
    delay_seconds: float = 0.0,
    max_rate_limit_retries: int = 3,
) -> list[list[float]]:
    """Embed a list of texts using Gemini's embedding model, returning one float vector per text."""
    if not texts:
        return []
    client = _get_client()
    model = embedding_model_name()
    config = types.EmbedContentConfig(
        task_type=task_type,
        output_dimensionality=output_dimensionality,
    )

    vectors: list[list[float]] = []
    for start in range(0, len(texts), batch_size):
        batch = texts[start:start + batch_size]
        response = _call_with_retry(
            lambda b=batch: client.models.embed_content(model=model, contents=b, config=config),
            model=model,
            env_var="GEMINI_EMBEDDING_MODEL",
            max_rate_limit_retries=max_rate_limit_retries,
        )
        embeddings = getattr(response, "embeddings", None) or []
        if len(embeddings) != len(batch):
            raise LLMError(f"Expected {len(batch)} embeddings from '{model}', got {len(embeddings)}.")
        for emb in embeddings:
            vectors.append([float(x) for x in emb.values])
        if delay_seconds > 0 and start + batch_size < len(texts):
            time.sleep(delay_seconds)
    return vectors


def embed_query(
    query: str,
    *,
    output_dimensionality: int = EMBEDDING_DIMENSIONS,
) -> list[float]:
    """Embed a single search query with RETRIEVAL_QUERY task type."""
    vectors = embed_texts(
        [query],
        task_type="RETRIEVAL_QUERY",
        output_dimensionality=output_dimensionality,
    )
    return vectors[0]
