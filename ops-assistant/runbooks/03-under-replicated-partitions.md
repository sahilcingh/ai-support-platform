# Under-replicated partitions

## Symptoms
- One or more partitions have fewer in-sync replicas (ISR) than replicas.
- The broker metric `UnderReplicatedPartitions` is above zero.
- Producers using `acks=all` see `NotEnoughReplicas` errors when the ISR falls below `min.insync.replicas`.

## Likely causes
- **A broker is down or restarting**, so its replicas cannot stay in sync.
- **A slow follower.** Disk, network or CPU pressure on a broker means it cannot fetch fast enough and falls out of the ISR after `replica.lag.time.max.ms`.
- **Heavy load.** A large traffic spike or a partition reassignment saturates replication.
- **Disk failure or a full disk** on the follower broker.

## What to check
- Which partitions are affected, and whether the missing replicas all belong to the same broker.
- Whether every broker is registered and reachable in cluster metadata.
- Disk usage, disk errors and network throughput on the affected brokers.
- Whether a reassignment or rolling restart is in progress.

## Safe next steps
- Bring the missing broker back or fix its disk and network problem; replicas rejoin the ISR automatically once they catch up.
- Avoid restarting other brokers while partitions are under-replicated, because that can make partitions unavailable.
- If a single-broker cluster is in use, replication factor is 1 and under-replication cannot happen, but there is also no redundancy.
