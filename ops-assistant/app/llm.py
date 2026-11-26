"""Thin wrapper around the Gemini API: text generation, JSON output and embeddings.

Keeps every Gemini detail in one file, so the graph only sees `generate()` and `embed()`.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import httpx
from google import genai
from google.genai import errors, types

from app.config import settings

# HTTP status codes worth retrying: rate limited (429) or a temporary server problem (5xx).
RETRYABLE = {429, 500, 502, 503, 504}


@dataclass
class LlmResponse:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0


def _is_daily_quota(exc: errors.APIError) -> bool:
    # Free-tier daily limits reset after hours; retrying in seconds only wastes time.
    return exc.code == 429 and "PerDay" in str(exc)


class GeminiLLM:
    def __init__(self, model: str | None = None, max_retries: int = 2) -> None:
        if not settings.gemini_api_key:
            raise RuntimeError("GEMINI_API_KEY is not set. Copy .env.example to .env and add your key.")
        self.model = model or settings.gemini_model
        # Passing an explicit model (tests, probes) means: use exactly that one, no fallback.
        self.fallback = None if model else settings.gemini_fallback_model
        self.max_retries = max_retries
        self.client = genai.Client(
            api_key=settings.gemini_api_key,
            http_options=types.HttpOptions(
                timeout=int(settings.llm_timeout_s * 1000),  # milliseconds
                # Turn off the SDK's own retries: _with_retry below is the only retry layer,
                # so worst-case latency stays predictable.
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )

    def generate(
        self, prompt: str, system: str | None = None, json_schema: dict[str, Any] | None = None
    ) -> LlmResponse:
        """Generate text. With json_schema, Gemini is constrained to return JSON matching it."""
        config = types.GenerateContentConfig(
            temperature=0.2,  # low: we want consistent, factual answers, not creativity
            system_instruction=system,
            response_mime_type="application/json" if json_schema else None,
            response_json_schema=json_schema,
        )
        try:
            response = self._with_retry(
                lambda: self.client.models.generate_content(model=self.model, contents=prompt, config=config)
            )
        except errors.APIError as exc:
            if exc.code not in RETRYABLE or not self.fallback or self.fallback == self.model:
                raise
            # Main model still overloaded or out of quota: switch for the rest of this process.
            print(f"[llm] {self.model} unavailable ({exc.code}), switching to {self.fallback}")
            self.model = self.fallback
            response = self._with_retry(
                lambda: self.client.models.generate_content(model=self.model, contents=prompt, config=config)
            )
        usage = response.usage_metadata
        return LlmResponse(
            text=response.text or "",
            input_tokens=(usage.prompt_token_count or 0) if usage else 0,
            output_tokens=(usage.candidates_token_count or 0) if usage else 0,
        )

    def embed(self, texts: list[str], task_type: str) -> list[list[float]]:
        """Embed texts. task_type is RETRIEVAL_DOCUMENT for runbook chunks, RETRIEVAL_QUERY for questions."""
        config = types.EmbedContentConfig(task_type=task_type, output_dimensionality=768)
        response = self._with_retry(
            lambda: self.client.models.embed_content(
                model=settings.gemini_embedding_model, contents=texts, config=config
            )
        )
        return [e.values for e in response.embeddings]

    def _with_retry(self, call):
        """Retry per-minute rate limits, server errors and dropped connections with backoff: 2s, 4s."""
        for attempt in range(self.max_retries + 1):
            try:
                return call()
            except httpx.TransportError as exc:  # connection dropped or reset mid-request
                if attempt == self.max_retries:
                    raise
                wait = 2 ** (attempt + 1)
                print(f"[llm] network error ({type(exc).__name__}), retrying in {wait}s")
                time.sleep(wait)
            except errors.APIError as exc:
                if exc.code not in RETRYABLE or _is_daily_quota(exc) or attempt == self.max_retries:
                    raise
                wait = 2 ** (attempt + 1)
                print(f"[llm] {exc.code} from Gemini, retrying in {wait}s")
                time.sleep(wait)
