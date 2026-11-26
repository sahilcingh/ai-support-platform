# Producer errors and timeouts

## Symptoms
- Producers log `Request timed out`, `Message timed out`, `NotLeaderForPartition` or `NotEnoughReplicas`.
- Produce latency rises, or the producer buffer fills and sends block.
- Upstream API calls that publish events become slow or fail.

## Likely causes
- **Broker unavailable or leader election in progress**, so the partition has no reachable leader for a while.
- **Too few in-sync replicas** for `acks=all` with the topic's `min.insync.replicas`.
- **Network latency or bandwidth limits** between producer and brokers.
- **Batching settings** (`linger.ms`, `batch.size`) or very large messages that exceed `message.max.bytes`.
- **Topic does not exist** and automatic topic creation is disabled.

## What to check
- Whether the target topic exists and every partition has a leader.
- Under-replicated partitions on the target topic.
- Producer error rate, retry count and record send latency.
- Message sizes compared with broker and topic size limits.

## Safe next steps
- Resolve broker or replication problems first; producers with retries enabled recover on their own.
- Keep idempotence enabled so retries do not create duplicates.
- Increase `delivery.timeout.ms` only for short, expected outages.
- Create missing topics explicitly with the intended partition count and replication factor.
