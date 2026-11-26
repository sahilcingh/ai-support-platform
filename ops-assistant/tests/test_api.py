"""API tests: response shape and validation. The agent and Kafka are faked."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app import api

FAKE_RESPONSE = {
    "answer": "**Answer:** ingestion-group is lagging with total lag 285.",
    "tools_used": [{"tool": "get_consumer_lag", "args": {"group": "ingestion-group"}}],
    "sources": ["07-document-ingestion-lag.md"],
    "latency_ms": 1234,
    "tool_results": [],
    "runbook_chunks": [],
    "trace": [{"node": "plan", "ms": 10}],
    "unsupported_numbers": [],
    "errors": [],
}


def test_ask_returns_expected_shape(monkeypatch):
    monkeypatch.setattr(api, "get_graph", lambda: object())
    monkeypatch.setattr(api, "ask", lambda question, graph: FAKE_RESPONSE)

    response = TestClient(api.app).post("/ask", json={"question": "Which groups are lagging?"})

    assert response.status_code == 200
    body = response.json()
    assert {"answer", "tools_used", "sources", "latency_ms"} <= body.keys()
    assert body["tools_used"] == [{"tool": "get_consumer_lag", "args": {"group": "ingestion-group"}}]
    assert body["sources"] == ["07-document-ingestion-lag.md"]
    assert isinstance(body["latency_ms"], int)


def test_ask_rejects_empty_question():
    response = TestClient(api.app).post("/ask", json={"question": ""})
    assert response.status_code == 422


def test_health_reports_kafka_down(monkeypatch):
    monkeypatch.setattr(api.kafka_tools, "list_topics", lambda: {"error": "KafkaException: Broker transport failure"})
    monkeypatch.setattr(api.settings, "gemini_api_key", "")

    body = TestClient(api.app).get("/health").json()

    assert body["status"] == "degraded"
    assert body["kafka"]["ok"] is False
    assert "Broker transport failure" in body["kafka"]["error"]
    assert body["llm"]["error"] == "GEMINI_API_KEY is not set"
