# Evaluation results

- Date: 2026-11-25
- Model: `gemini-3.5-flash-lite` (embeddings: `gemini-embedding-001`)
- Setup: single local Kafka broker with the simulator running (ingestion-group lagging)
- Questions completed: 10 of 10

| Metric | Result |
|---|---|
| Tool-selection accuracy (all expected tools called) | 10/10 |
| Grounded answers (every number found in tool output) | 10/10 |
| Expected runbook retrieved | 3/3 |
| Average latency | 9.8 s |

Notes on what these numbers mean:
- A small set of 10 questions, run once. It shows the agent works end to end; it is not a benchmark.
- Tool selection counts a question as correct when every expected tool was called. Extra calls are allowed and listed in the table below.
- Grounded means the guard found no number in the answer that was missing from tool output.
- Latency is end to end per question and includes Gemini retries after 503 (overloaded) responses.

| # | Question | Expected tools | Tools used | Tools | Grounded | Runbook | Latency |
|---|---|---|---|---|---|---|---|
| 1 | Which consumer groups are lagging? | get_consumer_lag | cluster_health, get_consumer_lag | yes | yes | yes | 31.2 s |
| 2 | Why are uploaded documents stuck in PENDING? | get_consumer_lag | cluster_health, list_consumer_groups, get_consumer_lag | yes | yes | yes | 6.2 s |
| 3 | Show the lag of ingestion-group for each partition. | get_consumer_lag | get_consumer_lag | yes | yes | n/a | 7.4 s |
| 4 | Is analytics-group keeping up with chat.events? | get_consumer_lag | get_consumer_lag, describe_topic | yes | yes | n/a | 4.7 s |
| 5 | Are any partitions under-replicated? | cluster_health | cluster_health | yes | yes | yes | 12.1 s |
| 6 | Give me a health summary of the cluster. | cluster_health | cluster_health | yes | yes | n/a | 14.9 s |
| 7 | Which topics exist and how many partitions does each have? | list_topics | list_topics | yes | yes | n/a | 3.9 s |
| 8 | Describe the doc.ingestion topic: partition leaders and in-sync replicas. | describe_topic | describe_topic | yes | yes | n/a | 3.6 s |
| 9 | List all consumer groups and their states. | list_consumer_groups | list_consumer_groups | yes | yes | n/a | 8.2 s |
| 10 | How many brokers are in the cluster and which one is the controller? | cluster_health | cluster_health | yes | yes | n/a | 5.8 s |
