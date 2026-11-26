"""The LangGraph agent.

    START -> plan -> run_tools -> (needs more data? -> plan, once) -> retrieve -> answer -> guard -> END
                                                                                  ^          |
                                                                                  +----------+ (unsupported numbers, once)

- plan:      Gemini picks read-only Kafka tools (JSON output, validated; falls back to cluster_health).
- run_tools: runs them. Tools never raise; failures come back as {"error": ...}.
- retrieve:  searches the runbooks with the question plus key findings from the tool results.
- answer:    Gemini writes the answer using ONLY the tool results and runbook chunks.
- guard:     every number in the answer must appear in the tool results (or question/runbooks).

Limits: at most 1 replan and 1 regeneration, so at most 4 LLM calls per question.

CLI: python -m app.graph "Which consumer groups are lagging?"
"""

from __future__ import annotations

import json
import operator
import re
import sys
import time
from typing import Annotated, Any, Callable, TypedDict

from langgraph.graph import END, START, StateGraph

from app.config import settings
from app.kafka_tools import TOOLS
from app.rag import search_runbooks

MAX_TOOL_CALLS = 5
MAX_ANSWER_ATTEMPTS = 2  # first answer + one regeneration after a guard failure

# Tools that need an argument, and its name. All other tools take none.
TOOL_ARGS = {"get_consumer_lag": "group", "describe_topic": "topic"}


class AgentState(TypedDict, total=False):
    question: str
    plan: list[dict]  # tool calls chosen by the latest plan step
    # Annotated with operator.add: each node returns new items and LangGraph appends them.
    tool_results: Annotated[list[dict], operator.add]
    runbook_chunks: list[dict]
    answer: str
    answer_attempts: int
    guard_warning: str | None  # set when the guard wants the answer regenerated
    unsupported_numbers: list[str]
    llm_failed: bool
    replans: int
    steps: Annotated[int, operator.add]
    errors: Annotated[list[str], operator.add]
    trace: Annotated[list[dict], operator.add]  # per-node latency and token usage


# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------

PLAN_SYSTEM = """You plan read-only diagnostic calls for an Apache Kafka cluster.
Pick the smallest set of tools that answers the question. Never invent group or topic
names: use names from the question or from earlier tool results only.
If the question is general or unclear, use cluster_health."""

ANSWER_SYSTEM = """You are a Kafka operations assistant. Answer using ONLY the tool results
and runbook excerpts provided. Rules:
- Every number you write must be copied exactly from the tool results. Do not calculate
  new numbers (no sums, rates, percentages or estimates).
- Cite runbooks by file name in square brackets, for example [01-high-consumer-lag.md].
- If a tool returned an error or data is missing, say so plainly. Never guess.
- Read-only: suggest what to check or change, but you cannot change anything yourself.

Format (Markdown):
**Answer:** one or two sentences.
**Evidence:** bullet points with the actual numbers.
**Likely causes and what to check:** bullet points, each citing a runbook.
**Missing data:** only if something could not be retrieved."""


def _plan_schema(tool_names: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "tool_calls": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "tool": {"type": "string", "enum": tool_names},
                        "group": {"type": "string", "description": "consumer group, for get_consumer_lag"},
                        "topic": {"type": "string", "description": "topic name, for describe_topic"},
                    },
                    "required": ["tool"],
                },
            }
        },
        "required": ["tool_calls"],
    }


def _tool_catalog(tools: dict[str, Callable]) -> str:
    lines = []
    for name, fn in tools.items():
        arg = TOOL_ARGS.get(name)
        signature = f"{name}({arg})" if arg else f"{name}()"
        lines.append(f"- {signature}: {(fn.__doc__ or '').strip().splitlines()[0]}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Pure helpers (unit tested directly)
# ---------------------------------------------------------------------------

def validate_plan(raw: str, tools: dict[str, Callable]) -> list[dict]:
    """Parse the planner's JSON into [{"tool": name, "args": {...}}]. Raises ValueError if invalid."""
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"not valid JSON: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("tool_calls"), list):
        raise ValueError("expected an object with a 'tool_calls' list")

    calls: list[dict] = []
    for item in data["tool_calls"]:
        name = item.get("tool") if isinstance(item, dict) else None
        if name not in tools:
            raise ValueError(f"unknown tool: {name!r}")
        args = {}
        if name in TOOL_ARGS:
            arg = TOOL_ARGS[name]
            value = item.get(arg)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} needs a '{arg}' argument")
            args[arg] = value.strip()
        call = {"tool": name, "args": args}
        if call not in calls:  # drop duplicates
            calls.append(call)
    if len(calls) > MAX_TOOL_CALLS:
        raise ValueError(f"too many tool calls ({len(calls)} > {MAX_TOOL_CALLS})")
    return calls


def needs_more_data(tool_results: list[dict]) -> bool:
    """True when results mention consumer groups whose per-partition lag we have not fetched yet."""
    seen: set[str] = set()
    detailed: set[str] = set()
    for r in tool_results:
        result = r["result"]
        if r["tool"] == "cluster_health":
            seen |= {g["group"] for g in result.get("lagging_groups", [])}
        elif r["tool"] == "list_consumer_groups":
            seen |= {g["group"] for g in result.get("groups", [])}
        elif r["tool"] == "get_consumer_lag":
            detailed.add(r["args"]["group"])
    return bool(seen - detailed)


def key_findings(tool_results: list[dict]) -> list[str]:
    """Short phrases describing problems in the tool results, used to improve runbook search."""
    findings = []
    for r in tool_results:
        result = r["result"]
        if "error" in result:
            findings.append("Kafka broker unreachable or request failed")
            continue
        if r["tool"] == "get_consumer_lag":
            group = result["group"]
            if result["total_lag"] > settings.lag_threshold:
                topics = sorted({p["topic"] for p in result["partitions"]})
                findings.append(f"high consumer lag on {group} reading {', '.join(topics)}")
            if 0 < result["members"] < len(result["partitions"]):
                findings.append(f"{group} has fewer consumers than partitions")
            if result["members"] == 0:
                findings.append(f"{group} has no active consumers")
        elif r["tool"] == "cluster_health":
            for g in result.get("lagging_groups", []):
                findings.append(f"high consumer lag on {g['group']}")
            if result.get("under_replicated_partitions"):
                findings.append("under-replicated partitions")
        elif r["tool"] == "describe_topic" and result.get("under_replicated_count"):
            findings.append(f"under-replicated partitions on {result['topic']}")
    return list(dict.fromkeys(findings))  # unique, keep order


_NUMBER = re.compile(r"(?<![\w.])\d+(?:\.\d+)?(?!\w)")
_LIST_MARKER = re.compile(r"^\s*\d+\.\s", re.MULTILINE)
_THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}\b)")


def _numbers(text: str) -> set[str]:
    text = _THOUSANDS.sub("", text)  # "1,234" -> "1234"
    text = _LIST_MARKER.sub("", text)  # "1. Check..." is numbering, not data
    out = set()
    for match in _NUMBER.findall(text):
        value = float(match)
        out.add(str(int(value)) if value.is_integer() else str(value))  # "07" and "7.0" -> "7"
    return out


def unsupported_numbers(answer: str, evidence_text: str) -> list[str]:
    """Numbers in the answer that never appear in the evidence (tool results, runbooks, question)."""
    return sorted(_numbers(answer) - _numbers(evidence_text), key=float)


# ---------------------------------------------------------------------------
# Graph
# ---------------------------------------------------------------------------

def build_graph(llm: Any, tools: dict[str, Callable] | None = None, search: Callable | None = None):
    """Build the compiled graph. llm, tools and search are injected so tests can pass fakes."""
    tools = tools if tools is not None else TOOLS
    search = search or search_runbooks
    plan_schema = _plan_schema(list(tools))

    def plan(state: AgentState) -> dict:
        start = time.perf_counter()
        is_replan = bool(state.get("tool_results"))
        prompt = f"Question: {state['question']}\n\nAvailable tools:\n{_tool_catalog(tools)}\n"
        if is_replan:
            prompt += (
                "\nResults so far:\n"
                + json.dumps(state["tool_results"], indent=1)
                + "\n\nReturn only ADDITIONAL calls needed to answer the question "
                "(for example get_consumer_lag for groups that matter). Return an empty list if you have enough."
            )

        calls: list[dict] | None = None
        errors: list[str] = []
        tokens = [0, 0]
        for attempt in range(2):  # first try + one retry, only when the output was invalid
            try:
                response = llm.generate(prompt, system=PLAN_SYSTEM, json_schema=plan_schema)
            except Exception as exc:  # API failure: llm.py already retried, so give up here
                errors.append(f"plan: LLM call failed: {type(exc).__name__}: {str(exc)[:200]}")
                break
            tokens[0] += response.input_tokens
            tokens[1] += response.output_tokens
            try:
                calls = validate_plan(response.text, tools)
                break
            except ValueError as exc:
                errors.append(f"plan attempt {attempt + 1} invalid: {exc}")
                prompt += f"\n\nYour previous output was invalid ({exc}). Return valid JSON only."

        if calls is None or (not calls and not is_replan):
            calls = [] if is_replan else [{"tool": "cluster_health", "args": {}}]
            errors.append("planner fell back to default")

        return {
            "plan": calls,
            "replans": state.get("replans", 0) + (1 if is_replan else 0),
            "steps": 1,
            "errors": errors,
            "trace": [_trace("replan" if is_replan else "plan", start, tokens, tools=[c["tool"] for c in calls])],
        }

    def run_tools(state: AgentState) -> dict:
        start = time.perf_counter()
        already = [{"tool": r["tool"], "args": r["args"]} for r in state.get("tool_results", [])]
        new_results = []
        for call in state["plan"]:
            if call in already:  # never run the same call twice
                continue
            result = tools[call["tool"]](**call["args"])
            new_results.append({"tool": call["tool"], "args": call["args"], "result": result})
        return {"tool_results": new_results, "steps": 1, "trace": [_trace("run_tools", start)]}

    def route_after_tools(state: AgentState) -> str:
        if state.get("replans", 0) == 0 and needs_more_data(state["tool_results"]):
            return "plan"
        return "retrieve"

    def retrieve(state: AgentState) -> dict:
        start = time.perf_counter()
        query = "; ".join([state["question"], *key_findings(state["tool_results"])])
        result = search(query)
        errors = [f"runbook search: {result['error']}"] if result.get("error") else []
        return {
            "runbook_chunks": result.get("chunks", []),
            "steps": 1,
            "errors": errors,
            "trace": [_trace("retrieve", start, query=query)],
        }

    def answer(state: AgentState) -> dict:
        start = time.perf_counter()
        runbooks = "\n\n".join(
            f"[{c['source']}] ({c['section']})\n{c['text']}" for c in state.get("runbook_chunks", [])
        )
        prompt = (
            f"Question: {state['question']}\n\n"
            f"Tool results (JSON):\n{json.dumps(state['tool_results'], indent=1)}\n\n"
            f"Runbook excerpts:\n{runbooks or '(none found)'}\n"
        )
        if state.get("guard_warning"):
            prompt += f"\nIMPORTANT: {state['guard_warning']}\n"

        attempts = state.get("answer_attempts", 0) + 1
        try:
            response = llm.generate(prompt, system=ANSWER_SYSTEM)
        except Exception as exc:
            return {
                "answer": f"Could not generate an answer: the LLM call failed ({type(exc).__name__}: {str(exc)[:200]}).",
                "answer_attempts": attempts,
                "llm_failed": True,
                "steps": 1,
                "errors": [f"answer: LLM call failed: {type(exc).__name__}"],
                "trace": [_trace("answer", start)],
            }
        return {
            "answer": response.text.strip(),
            "answer_attempts": attempts,
            "steps": 1,
            "trace": [_trace("answer", start, [response.input_tokens, response.output_tokens])],
        }

    def guard(state: AgentState) -> dict:
        start = time.perf_counter()
        if state.get("llm_failed"):
            return {"guard_warning": None, "steps": 1, "trace": [_trace("guard", start, result="skipped")]}

        evidence = " ".join(
            [
                state["question"],
                json.dumps(state["tool_results"]),
                *[c["source"] + " " + c["text"] for c in state.get("runbook_chunks", [])],
            ]
        )
        bad = unsupported_numbers(state["answer"], evidence)
        update: dict[str, Any] = {"unsupported_numbers": bad, "steps": 1, "guard_warning": None}

        if bad and state["answer_attempts"] < MAX_ANSWER_ATTEMPTS:
            update["guard_warning"] = (
                f"Your previous answer contained numbers not found in the tool results: {', '.join(bad)}. "
                "Rewrite it using only numbers that appear in the tool results."
            )
        elif bad:
            # Still failing after regeneration: keep the answer but flag it clearly.
            update["answer"] = (
                state["answer"] + f"\n\n_Note: these numbers could not be verified against tool output: {', '.join(bad)}._"
            )
        update["trace"] = [_trace("guard", start, result="regenerate" if update["guard_warning"] else "pass" if not bad else "flagged")]
        return update

    def route_after_guard(state: AgentState) -> str:
        return "answer" if state.get("guard_warning") else END

    graph = StateGraph(AgentState)
    graph.add_node("plan", plan)
    graph.add_node("run_tools", run_tools)
    graph.add_node("retrieve", retrieve)
    graph.add_node("answer", answer)
    graph.add_node("guard", guard)

    graph.add_edge(START, "plan")
    graph.add_edge("plan", "run_tools")
    graph.add_conditional_edges("run_tools", route_after_tools, {"plan": "plan", "retrieve": "retrieve"})
    graph.add_edge("retrieve", "answer")
    graph.add_edge("answer", "guard")
    graph.add_conditional_edges("guard", route_after_guard, {"answer": "answer", END: END})
    return graph.compile()


def _trace(node: str, start: float, tokens: list[int] | None = None, **extra: Any) -> dict:
    entry = {"node": node, "ms": round((time.perf_counter() - start) * 1000)}
    if tokens:
        entry["input_tokens"], entry["output_tokens"] = tokens
    return {**entry, **extra}


# ---------------------------------------------------------------------------
# Running a question
# ---------------------------------------------------------------------------

def ask(question: str, graph=None) -> dict[str, Any]:
    """Run one question through the graph and return a response dict (also used by the API)."""
    if graph is None:
        from app.llm import GeminiLLM

        graph = build_graph(GeminiLLM())

    start = time.perf_counter()
    # recursion_limit is a hard backstop; the longest legal path is 9 node runs.
    state = graph.invoke({"question": question, "steps": 0}, config={"recursion_limit": 12})
    latency_ms = round((time.perf_counter() - start) * 1000)

    response = {
        "answer": state["answer"],
        "tools_used": [{"tool": r["tool"], "args": r["args"]} for r in state["tool_results"]],
        "sources": sorted({c["source"] for c in state.get("runbook_chunks", [])}),
        "latency_ms": latency_ms,
        "tool_results": state["tool_results"],
        "runbook_chunks": state.get("runbook_chunks", []),
        "trace": state.get("trace", []),
        "unsupported_numbers": state.get("unsupported_numbers", []),
        "errors": state.get("errors", []),
    }
    _log_summary(question, response)
    return response


def _log_summary(question: str, response: dict[str, Any]) -> None:
    tokens_in = sum(t.get("input_tokens", 0) for t in response["trace"])
    tokens_out = sum(t.get("output_tokens", 0) for t in response["trace"])
    steps = " ".join(f"{t['node']}={t['ms']}ms" for t in response["trace"])
    tools = ",".join(t["tool"] for t in response["tools_used"])
    print(
        f"[request] q={question[:60]!r} tools={tools} latency={response['latency_ms']}ms "
        f"tokens={tokens_in}/{tokens_out} steps: {steps}",
        file=sys.stderr,
    )


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit('Usage: python -m app.graph "Which consumer groups are lagging?"')
    result = ask(" ".join(sys.argv[1:]))
    print(result["answer"])
    print("\nTools used:", ", ".join(f"{t['tool']}({', '.join(t['args'].values())})" for t in result["tools_used"]))
    print("Sources:   ", ", ".join(result["sources"]) or "none")
    if result["errors"]:
        print("Notes:     ", "; ".join(result["errors"]))
