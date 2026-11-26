# Consumer group rebalancing storms

## Symptoms
- The consumer group frequently changes state to `PREPARING_REBALANCE` or `COMPLETING_REBALANCE`.
- Consumers log partition revocations and assignments over and over.
- Lag rises in steps, because consumption pauses during every rebalance.

## Likely causes
- **Processing takes longer than `max.poll.interval.ms`.** The consumer does not call poll in time, is removed from the group, rejoins, and triggers another rebalance.
- **Missed heartbeats.** Long garbage collection pauses, CPU starvation or network issues exceed `session.timeout.ms`.
- **Unstable deployments.** Pods or instances restart repeatedly (crash loops, failing health checks, aggressive autoscaling).
- **Eager rebalancing protocol.** With the eager protocol every member gives up all partitions on each rebalance, which makes each one expensive.

## What to check
- How often the group state changes, and whether member count fluctuates.
- Consumer logs for messages about leaving the group because the poll interval was exceeded.
- Time spent processing one poll batch compared with `max.poll.interval.ms`.
- Restart counts and health check failures for the consumer instances.

## Safe next steps
- Reduce `max.poll.records` or speed up processing so each batch finishes well inside the poll interval.
- Raise `max.poll.interval.ms` only if long processing is expected and acceptable.
- Use the cooperative sticky assignor and static group membership (`group.instance.id`) to make rebalances cheaper and rarer.
- Fix the root cause of restarts before tuning timeouts.
