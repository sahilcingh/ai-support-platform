# Broker unavailable or controller changes

## Symptoms
- Clients log connection errors, metadata timeouts or `Broker transport failure`.
- Fewer brokers appear in cluster metadata than expected.
- The active controller changes frequently.
- Partitions led by the missing broker go offline or elect new leaders.

## Likely causes
- **Broker process crashed or was stopped** (out of memory, disk full, deployment).
- **Network problem** between clients and the broker, or between brokers and the controller quorum.
- **Wrong advertised listeners**, so clients reach the bootstrap server but cannot connect to the address the broker advertises.
- **Controller quorum instability** in KRaft mode, or ZooKeeper session expiry in ZooKeeper mode.

## What to check
- Broker count and controller ID from cluster metadata.
- Whether the bootstrap address and port are correct and reachable from the client.
- Broker logs for fatal errors, out-of-memory errors or disk errors.
- Container or host status for the broker process.
- That `advertised.listeners` matches an address clients can resolve.

## Safe next steps
- Restart the failed broker after fixing the underlying cause (disk space, memory, configuration).
- Restart brokers one at a time and wait for under-replicated partitions to return to zero between restarts.
- If clients cannot connect at all, confirm the bootstrap server setting before changing anything on the cluster.
