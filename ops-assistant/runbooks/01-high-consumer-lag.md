# High consumer lag

## Symptoms
- A consumer group's total lag (high watermark minus committed offset, summed over partitions) keeps growing instead of returning to near zero.
- Downstream data is stale: events are processed minutes or hours after they were produced.
- Lag is concentrated on some partitions, or spread evenly across all of them.

## Likely causes
- **Slow processing per message.** Each record does expensive work (parsing, external API or model calls, database writes) and the consumer cannot keep up with the produce rate.
- **Too few consumers for the partitions.** One consumer instance or one listener thread owns several partitions and processes them sequentially. Throughput only scales up to one consumer per partition.
- **Rebalancing.** Frequent rebalances pause consumption while partitions are reassigned (see the rebalancing runbook).
- **Downstream slowness.** A database, HTTP service or model server the consumer depends on is slow or rate limiting.
- **Traffic spike.** The produce rate temporarily exceeds normal capacity, for example a bulk import.
- **Uneven keys.** A hot key sends most traffic to one partition, so lag sits on that partition only.

## What to check
- Per-partition lag: is it on all partitions (capacity problem) or one partition (hot key or stuck consumer)?
- Number of active members in the group versus the number of partitions. If members is 1 and partitions is 3, a single consumer does all the work.
- Group state: `STABLE` is normal; `PREPARING_REBALANCE` or `COMPLETING_REBALANCE` repeatedly suggests a rebalancing problem.
- Whether lag is still growing or slowly shrinking: compare two readings a minute apart.
- Consumer application logs for errors, retries or slow external calls.

## Safe next steps
- Add consumer instances or listener threads, up to the number of partitions (for Spring Kafka, the `concurrency` setting on the listener container).
- Reduce per-message work, batch external calls, or move slow work off the consumer thread.
- If more parallelism than the partition count is needed, plan a partition increase carefully: it changes key-to-partition mapping for keyed topics.
- Do not reset offsets to skip lag unless the business has agreed that those messages may be lost.
