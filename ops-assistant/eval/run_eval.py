"""Evaluate the agent against the live local setup and write eval/results.md.

Measures, per question:
  - tool selection: were all expected tools called?
  - grounding: did every number in the answer appear in tool output (guard found nothing)?
  - runbook retrieval: was the expected runbook among the sources (when one is given)?
  - latency.

Progress is saved after each question to eval/progress.json, so if the free-tier
quota runs out mid-run, running the script again later continues where it stopped.

Run: python -m eval.run_eval                 (resume)
     python -m eval.run_eval --fresh         (start over)
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import yaml

from app.config import settings
from app.graph import ask, build_graph
from app.kafka_tools import get_consumer_lag
from app.llm import GeminiLLM

EVAL_DIR = Path(__file__).parent
PROGRESS = EVAL_DIR / "progress.json"
RESULTS = EVAL_DIR / "results.md"
DEFAULT_MODEL = "gemini-3.5-flash-lite"


def llm_failed(response: dict) -> bool:
    return any("LLM call failed" in e for e in response["errors"])


def score(item: dict, response: dict) -> dict:
    used = [t["tool"] for t in response["tools_used"]]
    expected = item["expected_tools"]
    source = item.get("expected_source")
    return {
        "question": item["question"],
        "expected_tools": expected,
        "used_tools": used,
        "tools_ok": all(t in used for t in expected),
        "extra_tools": sorted(set(used) - set(expected)),
        "grounded": not response["unsupported_numbers"],
        "unsupported_numbers": response["unsupported_numbers"],
        "expected_source": source,
        "source_ok": None if source is None else source in response["sources"],
        "sources": response["sources"],
        "latency_ms": response["latency_ms"],
        "llm_calls": sum(1 for t in response["trace"] if t["node"] in ("plan", "replan", "answer")),
        "tokens": sum(t.get("input_tokens", 0) + t.get("output_tokens", 0) for t in response["trace"]),
    }


def write_results(rows: list[dict], model: str, total: int) -> None:
    n = len(rows)
    tools_ok = sum(r["tools_ok"] for r in rows)
    grounded = sum(r["grounded"] for r in rows)
    with_source = [r for r in rows if r["source_ok"] is not None]
    source_ok = sum(r["source_ok"] for r in with_source)
    avg_latency = sum(r["latency_ms"] for r in rows) / n / 1000 if n else 0

    lines = [
        "# Evaluation results",
        "",
        f"- Date: {time.strftime('%Y-%m-%d')}",
        f"- Model: `{model}` (embeddings: `{settings.gemini_embedding_model}`)",
        f"- Setup: single local Kafka broker with the simulator running (ingestion-group lagging)",
        f"- Questions completed: {n} of {total}",
        "",
        "| Metric | Result |",
        "|---|---|",
        f"| Tool-selection accuracy (all expected tools called) | {tools_ok}/{n} |",
        f"| Grounded answers (every number found in tool output) | {grounded}/{n} |",
        f"| Expected runbook retrieved | {source_ok}/{len(with_source)} |",
        f"| Average latency | {avg_latency:.1f} s |",
        "",
        "Notes on what these numbers mean:",
        "- A small set of 10 questions, run once. It shows the agent works end to end; it is not a benchmark.",
        "- Tool selection counts a question as correct when every expected tool was called. "
        "Extra calls are allowed and listed in the table below.",
        "- Grounded means the guard found no number in the answer that was missing from tool output.",
        "- Latency is end to end per question and includes Gemini retries after 503 (overloaded) responses.",
        "",
        "| # | Question | Expected tools | Tools used | Tools | Grounded | Runbook | Latency |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for i, r in enumerate(rows, 1):
        runbook = "n/a" if r["source_ok"] is None else ("yes" if r["source_ok"] else "no")
        lines.append(
            f"| {i} | {r['question']} | {', '.join(r['expected_tools'])} | {', '.join(r['used_tools'])} | "
            f"{'yes' if r['tools_ok'] else 'no'} | {'yes' if r['grounded'] else 'no: ' + ', '.join(r['unsupported_numbers'])} | "
            f"{runbook} | {r['latency_ms'] / 1000:.1f} s |"
        )
    RESULTS.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--fresh", action="store_true", help="ignore saved progress")
    parser.add_argument("--pause", type=float, default=5.0, help="seconds between questions (rate limits)")
    parser.add_argument("--report-only", action="store_true", help="rewrite results.md from saved progress")
    args = parser.parse_args()

    items = yaml.safe_load((EVAL_DIR / "questions.yaml").read_text(encoding="utf-8"))
    progress: dict = {} if args.fresh or not PROGRESS.exists() else json.loads(PROGRESS.read_text(encoding="utf-8"))
    if args.report_only:
        write_results(progress.get("rows", []), progress.get("model", args.model), len(items))
        print(f"Results written to {RESULTS}")
        return
    if progress.get("model") not in (None, args.model):
        raise SystemExit(f"Saved progress used {progress['model']}. Use --fresh or --model {progress['model']}.")
    progress["model"] = args.model
    rows: list[dict] = progress.setdefault("rows", [])
    done = {r["question"] for r in rows}

    lag = get_consumer_lag("ingestion-group")
    if "error" in lag or lag["total_lag"] <= settings.lag_threshold:
        print("WARNING: ingestion-group is not lagging. Start the simulator first (tasks simulate) for meaningful results.")

    graph = build_graph(GeminiLLM(model=args.model))  # explicit model: no fallback, one model for every question
    for item in items:
        if item["question"] in done:
            continue
        print(f"\n>>> {item['question']}")
        response = ask(item["question"], graph)
        if llm_failed(response):
            print("LLM call failed (likely quota). Progress saved; run again later to resume.")
            print("   ", "; ".join(response["errors"])[:300])
            break
        row = score(item, response)
        rows.append(row)
        PROGRESS.write_text(json.dumps(progress, indent=1), encoding="utf-8")
        print(f"    tools_ok={row['tools_ok']} grounded={row['grounded']} source_ok={row['source_ok']} "
              f"latency={row['latency_ms']}ms used={row['used_tools']}")
        time.sleep(args.pause)

    write_results(rows, args.model, len(items))
    print(f"\n{len(rows)}/{len(items)} questions done. Results written to {RESULTS}")


if __name__ == "__main__":
    main()
