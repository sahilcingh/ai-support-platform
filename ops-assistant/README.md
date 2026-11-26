# Kafka Ops Assistant

A read-only AI agent that diagnoses Apache Kafka problems in plain English. Ask *"Why are uploaded documents stuck in PENDING?"* and it inspects live consumer-group lag and partition health through read-only Kafka tools, retrieves the relevant runbooks with RAG, and answers with real numbers and runbook citations. A guard step rejects any answer that contains numbers not found in the tool output. Built with **Python, LangGraph, Gemini, Chroma, confluent-kafka, FastAPI and Streamlit**.

It is the operations layer for the [Distributed AI Support Platform](../README.md) in this repository, a Kafka-based document ingestion and RAG chat system. Its simulator reproduces that platform's real topic, consumer group and bottleneck. It is a standalone Python project in this folder; the Java services are unchanged.

<!-- Add a screenshot of the UI answering a question: save it as docs/ui.png and uncomment the next line. -->
<!-- ![Kafka Ops Assistant answering "Why are uploaded documents stuck in PENDING?"](docs/ui.png) -->
<!-- Demo video (2 min): add link here -->

## Example

> **Q:** Why are uploaded documents stuck in PENDING?
>
> **Answer:** Uploaded documents are stuck in PENDING because the consumer group `ingestion-group` has heavy consumer lag across all 3 partitions of the `doc.ingestion` topic, while only 1 consumer member (`ingestion-service`) is assigned to process them.
>
> **Evidence:** total lag 6266 across 1 member · partition 0: committed 1672, high watermark 3533, lag 1861 · partition 1: lag 2235 · partition 2: lag 2170
>
> **Likely causes and what to check:** single consumer owns all 3 partitions, so they are processed one message at a time; scale to 3 consumers `[07-document-ingestion-lag.md]` · check Ollama embedding response time `[07-document-ingestion-lag.md]` · ...
>
> *Tools: `cluster_health()`, `get_consumer_lag(ingestion-group)` · Number guard: passed*

(A real response from the API, shortened.)

## Upgrade to ai-support-platform

`ai-support-platform` uploads documents through an async Kafka pipeline: the ingestion-service publishes a `DocumentEvent` to `doc.ingestion` (3 partitions), and a `@KafkaListener` in consumer group `ingestion-group` parses each file with Tika, embeds every chunk with Ollama, and stores the vectors in pgvector. That pipeline had no operational tooling. This project adds it:

| Before | After |
|---|---|
| A slow pipeline shows up only as documents stuck in `PENDING` | The agent reports per-partition lag for `ingestion-group` and explains the cause |
| Finding the bottleneck means reading code and broker CLI output | The agent finds that **one listener thread owns all 3 partitions** (Spring Kafka's default concurrency of 1) and suggests `concurrency = "3"` |
| Ops knowledge lives in people's heads | 7 runbooks, including one written for this pipeline, retrieved by RAG and cited in answers |
| No health endpoint for Kafka | `GET /health` reports broker and LLM reachability |

The simulator mirrors the platform exactly where it matters: same topic name and partition count, same consumer group, same `DocumentEvent` JSON shape and `__TypeId__` header, and the same single-threaded per-chunk embedding cost. `chat.events` / `analytics-group` stand in for the feed of the platform's planned (not yet built) analytics-service.

To point the agent at the real platform instead of the simulator, start the platform's broker (also on `localhost:9092`) instead of this repo's `docker compose`. The tools are generic and need no changes.

## Architecture

```mermaid
flowchart LR
    subgraph Clients
        UI[Streamlit UI :8501] -->|HTTP| API[FastAPI :8000<br/>POST /ask, GET /health]
        CLI[CLI: python -m app.graph]
    end

    subgraph Agent["LangGraph agent"]
        P[plan] --> T[run_tools]
        T -->|groups found without lag detail,<br/>at most once| P
        T --> R[retrieve]
        R --> A[answer]
        A --> G[guard]
        G -->|numbers not in tool output,<br/>at most once| A
    end

    API --> P
    CLI --> P
    P <-->|JSON plan| LLM[Gemini]
    A <--> LLM
    T -->|read-only AdminClient| K[(Kafka<br/>KRaft broker)]
    R -->|similarity search| C[(Chroma<br/>runbook chunks)]

    subgraph Simulator
        PR[producer] --> K
        K --> SC[slow consumer<br/>ingestion-group]
        K --> FC[fast consumer<br/>analytics-group]
    end
```

| Node | What it does |
|---|---|
| **plan** | Gemini returns JSON listing which tools to call (schema-constrained). The output is validated: unknown tools or missing arguments trigger one retry, then a fallback to `cluster_health()`. |
| **run_tools** | Runs the chosen read-only tools. Tools never raise; failures (broker down, timeout) come back as `{"error": ...}` so the agent can explain them. |
| **replan** (conditional) | If results mention consumer groups whose per-partition lag was not fetched (for example `cluster_health` found a lagging group), plan once more with the results in view. |
| **retrieve** | Searches the runbooks with the question plus findings from the tools ("ingestion-group has fewer consumers than partitions"), at most 2 sections per runbook. |
| **answer** | Gemini answers using only tool results and runbook excerpts: direct answer, evidence with numbers, likely causes with citations, missing data. |
| **guard** | Extracts every number from the answer and checks it appears in the tool output, question or runbooks. If not, regenerate once with a warning; if it still fails, the answer is flagged. |

At most 1 replan and 1 regeneration, so a question costs at most 4 LLM calls.

## Quick start

Requires Docker, Python 3.12 and a free [Gemini API key](https://aistudio.google.com/).

```bash
cd ops-assistant
cp .env.example .env                 # then set GEMINI_API_KEY
make venv up seed index              # venv + deps, Kafka, topics, runbook index
make simulate                        # terminal 1: load + a lagging consumer group
make run                             # terminal 2: API :8000, UI http://localhost:8501
```

On Windows use `tasks <target>` in Command Prompt or `.\tasks <target>` in PowerShell (for example `.\tasks up`). Kafka UI is at http://localhost:8090. Ask from the terminal with `make ask Q="Which consumer groups are lagging?"`.

## Design decisions

**Why LangGraph.** The flow is a small state machine with two loops (replan, regenerate) that must be bounded. LangGraph makes the state, nodes and edges explicit, so routing is plain Python functions that can be unit tested with a fake LLM, instead of logic hidden inside a prompt.

**Why read-only tools.** An agent that can delete topics or reset offsets is one bad completion away from an outage. The agent can only reach the five functions in `TOOLS`, which only read metadata and offsets. A test fails if any write call (`create_topics`, `delete_records`, `alter_consumer_group_offsets`, `produce`, ...) appears in `kafka_tools.py`. Topic creation lives in a separate setup script the agent cannot call.

**How lag is calculated.** `lag = high watermark - committed offset`, per partition, then summed. Two edge cases are handled explicitly and tested: a partition the group never committed to counts every retained message (`high - low`, matching `auto.offset.reset=earliest`), and a committed offset that retention already deleted counts from the low watermark. Partitions the group has no commit for at all are still listed, so unassigned partitions cannot hide lag. Each partition also shows which consumer owns it, which is how the agent spots one consumer owning several partitions.

**How grounding is enforced.** The answer prompt forbids new numbers, and the guard node checks it in code: every number in the answer must appear in the tool results, question or retrieved runbooks (list numbering and thousands separators are normalised). I added this after a model in an earlier project confidently reported figures that were not in its data.

**Failure handling.** Kafka errors become error objects the agent explains. Gemini calls have a timeout, retry with exponential backoff on 429/5xx and dropped connections, do not retry daily-quota errors (they reset after hours), and fall back once to a second model. The planner falls back to `cluster_health()` if the LLM is unreachable, so the user still gets data.

**Windows and Docker Desktop.** All Kafka clients force IPv4 (`broker.address.family=v4`). `localhost` also resolves to IPv6, where Docker Desktop's port forward hangs instead of refusing, which made each new client stall 10-20 seconds and once crashed librdkafka mid-request.

## Evaluation

`make eval` runs 10 questions against the live setup (simulator running) and records which tools were called, whether the guard found unsupported numbers, whether the expected runbook was retrieved, and latency. Results from `eval/results.md`:

| Metric | Result |
|---|---|
| Tool-selection accuracy (all expected tools called) | 10/10 |
| Grounded answers (every number found in tool output) | 10/10 |
| Expected runbook retrieved | 3/3 |
| Average latency | 9.8 s |

Model `gemini-3.5-flash-lite`, embeddings `gemini-embedding-001`, single local broker, run on 2026-11-25. This is a small set run once: it shows the agent works end to end, not that it is accurate in general. Extra tool calls are allowed (see the per-question table in [eval/results.md](eval/results.md)), and latency includes retries after Gemini 503 responses. The run saves progress after each question, so a free-tier quota stop can be resumed.

## Tests

```bash
make test        # 28 tests, no Kafka or LLM needed
```

- `tests/test_kafka_tools.py`: lag maths (including never-committed and retention-deleted offsets), mocked AdminClient, unreachable broker, read-only guarantee.
- `tests/test_graph.py`: routing with a fake LLM: replan once, fallback on invalid plans and API failures, guard regeneration and flagging.
- `tests/test_api.py`: response shape, validation, health when Kafka is down.

## Project structure

```
app/            config, kafka_tools (read-only tools), rag, llm (Gemini), graph (LangGraph), api, ui
runbooks/       7 Markdown runbooks: symptoms, likely causes, what to check, safe next steps
simulator/      producer, slow consumer (ingestion-group), fast consumer (analytics-group)
scripts/        seed_topics, watch_lag, run_app
eval/           questions.yaml, run_eval.py, results.md
tests/          unit tests
```

## Limitations and next steps

- Single broker with replication factor 1, so under-replication and controller failover are never exercised for real; the tools handle them but were only tested with mocks.
- No authentication on the API and no TLS/SASL to Kafka.
- Metrics come from the Kafka Admin API only. Broker-level metrics (disk, request latency, ISR shrink rate) would need JMX or Prometheus.
- The evaluation set is small and the free Gemini tier limits how often it can run.
- Next: a Prometheus exporter as a second data source, lag trend over time (growing vs. recovering), and running the agent against the full ai-support-platform stack in CI.
