# Disk usage and log retention

## Symptoms
- Broker disk usage grows steadily and approaches capacity.
- Brokers shut down or partitions go offline when a log directory is full.
- Consumers that fall far behind find their committed offset is older than the earliest retained offset and jump according to `auto.offset.reset`.

## Likely causes
- **Retention too long** (`retention.ms` or `retention.bytes`) for the incoming data volume.
- **Traffic growth** without a matching retention or capacity review.
- **Compacted topics** whose keys never get tombstones, so they never shrink.
- **Large segments** (`segment.bytes`, `segment.ms`) that delay deletion, because Kafka deletes whole closed segments only.

## What to check
- Disk usage per broker and per log directory.
- The largest topics by size and their retention settings.
- Whether a lagging consumer group depends on data that retention is about to delete.

## Safe next steps
- Lower retention on non-critical topics after confirming with their owners.
- Add disk capacity or brokers and rebalance partitions across them.
- Fix consumer lag before shortening retention on topics where consumers are behind, otherwise unread data is lost.
