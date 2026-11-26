"""Graph routing tests with a fake LLM, fake Kafka tools and fake runbook search."""

from __future__ import annotations

import json

import pytest

from app.graph import ask, build_graph, unsupported_numbers, validate_plan
from app.llm import LlmResponse

# --------------------------------------------------------------------------
# Fakes
# --------------------------------------------------------------------------


class FakeLLM:
    """Returns scripted responses in order and records every prompt."""

    def __init__(self, responses: list[str]):
        self.responses = list(responses)
        self.prompts: list[str] = []

    def generate(self, prompt, system=None, json_schema=None):
        self.prompts.append(prompt)
        return LlmResponse(text=self.responses.pop(0), input_tokens=10, output_tokens=5)


def plan(*calls: dict) -> str:
    return json.dumps({"tool_calls": list(calls)})


LAG = {
    "group": "ingestion-group",
    "state": "STABLE",
    "members": 1,
    "partitions": [
        {"topic": "doc.ingestion", "partition": 0, "committed_offset": 10, "high_watermark": 150, "lag": 140, "consumer": "ingestion-service"},
        {"topic": "doc.ingestion", "partition": 1, "committed_offset": 20, "high_watermark": 120, "lag": 100, "consumer": "ingestion-service"},
        {"topic": "doc.ingestion", "partition": 2, "committed_offset": 5, "high_watermark": 50, "lag": 45, "consumer": "ingestion-service"},
    ],
    "total_lag": 285,
}


def fake_tools(calls: list):
    def cluster_health():
        """Broker count, controller, under-replicated partitions and lagging groups."""
        calls.append(("cluster_health",))
        return {"brokers": 1, "controller_id": 1, "under_replicated_partitions": [], "lag_threshold": 100, "lagging_groups": []}

    def list_consumer_groups():
        """All consumer group IDs and their state."""
        calls.append(("list_consumer_groups",))
        return {"groups": [{"group": "ingestion-group", "state": "STABLE"}]}

    def get_consumer_lag(group):
        """Per-partition lag for one group."""
        calls.append(("get_consumer_lag", group))
        return LAG if group == "ingestion-group" else {"error": f"group {group} not found"}

    def describe_topic(topic):
        """Per-partition replicas."""
        return {"topic": topic, "partitions": [], "under_replicated_count": 0}

    def list_topics():
        """Topic names."""
        return {"topics": []}

    return {f.__name__: f for f in [list_topics, describe_topic, list_consumer_groups, get_consumer_lag, cluster_health]}


class FakeSearch:
    def __init__(self):
        self.queries: list[str] = []

    def __call__(self, query):
        self.queries.append(query)
        return {"chunks": [{"source": "07-document-ingestion-lag.md", "section": "Likely causes", "text": "Single listener thread."}]}


@pytest.fixture
def setup():
    def make(responses):
        llm, calls, search = FakeLLM(responses), [], FakeSearch()
        graph = build_graph(llm, tools=fake_tools(calls), search=search)
        return graph, llm, calls, search

    return make


# --------------------------------------------------------------------------
# Routing
# --------------------------------------------------------------------------


def test_simple_path_without_replan(setup):
    graph, llm, calls, search = setup(
        [plan({"tool": "cluster_health"}), "**Answer:** The cluster has 1 broker and no lagging groups."]
    )

    result = ask("Give me a health summary", graph)

    assert [t["tool"] for t in result["tools_used"]] == ["cluster_health"]
    assert len(llm.prompts) == 2  # plan + answer
    assert [t["node"] for t in result["trace"]] == ["plan", "run_tools", "retrieve", "answer", "guard"]
    assert result["sources"] == ["07-document-ingestion-lag.md"]
    assert result["unsupported_numbers"] == []


def test_replans_once_to_fetch_lag_for_discovered_groups(setup):
    graph, llm, calls, search = setup(
        [
            plan({"tool": "list_consumer_groups"}),
            plan({"tool": "get_consumer_lag", "group": "ingestion-group"}),
            "**Answer:** ingestion-group is lagging with total lag 285.",
        ]
    )

    result = ask("Which consumer groups are lagging?", graph)

    assert calls == [("list_consumer_groups",), ("get_consumer_lag", "ingestion-group")]
    assert [t["node"] for t in result["trace"]][:4] == ["plan", "run_tools", "replan", "run_tools"]
    # The replan prompt shows the model what the first tools returned.
    assert "ingestion-group" in llm.prompts[1]
    # Findings from the tool results are added to the runbook search query.
    assert "high consumer lag on ingestion-group" in search.queries[0]
    assert "fewer consumers than partitions" in search.queries[0]


def test_replan_happens_at_most_once(setup):
    # The replan returns a call for an unknown group, so lag details are still "missing",
    # but the graph must not plan a third time.
    graph, llm, calls, _ = setup(
        [
            plan({"tool": "list_consumer_groups"}),
            plan({"tool": "get_consumer_lag", "group": "other-group"}),
            "**Answer:** Could not fetch lag.",
        ]
    )

    result = ask("Which groups are lagging?", graph)

    assert sum(1 for t in result["trace"] if t["node"] in ("plan", "replan")) == 2
    assert len(llm.prompts) == 3


def test_invalid_plan_retries_then_falls_back_to_cluster_health(setup):
    graph, llm, calls, _ = setup(["not json", plan({"tool": "drop_topic"}), "**Answer:** Healthy."])

    result = ask("Something weird", graph)

    assert calls == [("cluster_health",)]
    assert "invalid" in llm.prompts[1]  # retry prompt includes the validation error
    assert any("fell back" in e for e in result["errors"])


def test_llm_api_failure_falls_back_without_wasting_calls(setup):
    class DownLLM(FakeLLM):
        def generate(self, prompt, system=None, json_schema=None):
            self.prompts.append(prompt)
            raise RuntimeError("503 UNAVAILABLE")

    llm, calls = DownLLM([]), []
    graph = build_graph(llm, tools=fake_tools(calls), search=FakeSearch())

    result = ask("Give me a health summary", graph)

    assert calls == [("cluster_health",)]  # Kafka data is still collected
    assert len(llm.prompts) == 2  # one plan call (no validation retry) + one answer call
    assert result["answer"].startswith("Could not generate an answer")


def test_guard_regenerates_answer_with_invented_number(setup):
    graph, llm, calls, _ = setup(
        [
            plan({"tool": "get_consumer_lag", "group": "ingestion-group"}),
            "**Answer:** Lag is 999 messages.",  # 999 is not in the tool results
            "**Answer:** Lag is 285 messages.",
        ]
    )

    result = ask("Why is ingestion-group lagging?", graph)

    assert "999" in llm.prompts[2]  # the warning names the bad number
    assert result["answer"] == "**Answer:** Lag is 285 messages."
    assert result["unsupported_numbers"] == []
    assert [t["node"] for t in result["trace"]][-3:] == ["guard", "answer", "guard"]


def test_guard_flags_answer_if_regeneration_still_invents_numbers(setup):
    graph, llm, _, _ = setup(
        [
            plan({"tool": "get_consumer_lag", "group": "ingestion-group"}),
            "**Answer:** Lag is 999.",
            "**Answer:** Lag is 998.",
        ]
    )

    result = ask("Why is ingestion-group lagging?", graph)

    assert len(llm.prompts) == 3  # no third answer attempt
    assert "could not be verified" in result["answer"]
    assert result["unsupported_numbers"] == ["998"]


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------


def test_validate_plan_rejects_bad_output():
    tools = fake_tools([])
    with pytest.raises(ValueError, match="unknown tool"):
        validate_plan(plan({"tool": "delete_topics"}), tools)
    with pytest.raises(ValueError, match="needs a 'group'"):
        validate_plan(plan({"tool": "get_consumer_lag"}), tools)
    with pytest.raises(ValueError, match="JSON"):
        validate_plan("nope", tools)


def test_validate_plan_drops_duplicates():
    calls = validate_plan(plan({"tool": "cluster_health"}, {"tool": "cluster_health"}), fake_tools([]))
    assert calls == [{"tool": "cluster_health", "args": {}}]


def test_unsupported_numbers_ignores_list_markers_commas_and_filenames():
    evidence = '{"total_lag": 1234, "partition": 2} 07-document-ingestion-lag.md'
    answer = "1. Total lag is 1,234 on partition 2 [07-document-ingestion-lag.md].\n2. Lag grew 15%."
    assert unsupported_numbers(answer, evidence) == ["15"]
