"""HTTP API for the agent.

POST /ask     {"question": "..."} -> answer, tools used, runbook sources, latency
GET  /health  is Kafka reachable? is the LLM configured and reachable?

Run: uvicorn app.api:app --port 8000
"""

from __future__ import annotations

import functools
from typing import Any

from fastapi import FastAPI
from pydantic import BaseModel, Field

from app import kafka_tools
from app.config import settings
from app.graph import ask, build_graph

app = FastAPI(title="Kafka Ops Assistant", version="1.0.0")


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500)


class ToolCall(BaseModel):
    tool: str
    args: dict[str, str]


class AskResponse(BaseModel):
    answer: str
    tools_used: list[ToolCall]
    sources: list[str]
    latency_ms: int
    # Extra detail for the UI's "show your work" section.
    tool_results: list[dict[str, Any]]
    trace: list[dict[str, Any]]
    unsupported_numbers: list[str]
    errors: list[str]


@functools.lru_cache(maxsize=1)
def get_llm():
    """Create the Gemini client once, on first use (so /health works without an API key)."""
    from app.llm import GeminiLLM

    return GeminiLLM()


@functools.lru_cache(maxsize=1)
def get_graph():
    return build_graph(get_llm())


# Plain "def" (not async): the graph makes blocking calls, so FastAPI runs it in a thread pool.
@app.post("/ask", response_model=AskResponse)
def ask_endpoint(request: AskRequest) -> dict[str, Any]:
    return ask(request.question, get_graph())


@app.get("/health")
def health() -> dict[str, Any]:
    kafka = kafka_tools.list_topics()
    kafka_status = {"ok": "error" not in kafka, "bootstrap": settings.kafka_bootstrap}
    if "error" in kafka:
        kafka_status["error"] = kafka["error"]

    llm_status: dict[str, Any] = {"ok": False, "model": settings.gemini_model}
    if not settings.gemini_api_key:
        llm_status["error"] = "GEMINI_API_KEY is not set"
    else:
        try:
            # Reading model metadata checks key and network without using generation quota.
            llm = get_llm()
            llm.client.models.get(model=llm.model)
            llm_status["ok"] = True
        except Exception as exc:
            llm_status["error"] = f"{type(exc).__name__}: {str(exc)[:200]}"

    return {"status": "ok" if kafka_status["ok"] and llm_status["ok"] else "degraded", "kafka": kafka_status, "llm": llm_status}
