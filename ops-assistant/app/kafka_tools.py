"""Read-only Kafka tools used by the agent.

Every tool:
  - only reads metadata and offsets (never creates, deletes, alters, resets or produces),
  - returns a plain JSON-serialisable dict, so the LLM can read it directly,
  - returns {"error": ...} instead of raising, so the agent can explain the problem
    (for example "Kafka is unreachable") instead of crashing.
"""

from __future__ import annotations

import functools
from typing import Any, Callable

from confluent_kafka import ConsumerGroupTopicPartitions, TopicPartition
from confluent_kafka.admin import AdminClient, OffsetSpec

from app.config import kafka_client_config, settings

# Kafka uses -1001 (OFFSET_INVALID) to mean "this group never committed an offset here".
NO_COMMITTED_OFFSET = -1001

# Registry of every function the agent may call. A test asserts it only holds read-only tools.
TOOLS: dict[str, Callable[..., dict[str, Any]]] = {}


def kafka_tool(func: Callable[..., dict[str, Any]]) -> Callable[..., dict[str, Any]]:
    """Register a tool and turn any exception into an error dict."""

    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> dict[str, Any]:
        try:
            return func(*args, **kwargs)
        except Exception as exc:  # broker down, timeout, unknown group, ...
            # A future timing out raises TimeoutError with an empty message; make it readable.
            detail = str(exc) or f"no response from Kafka within {settings.kafka_timeout_s}s"
            return {
                "tool": func.__name__,
                "error": f"{type(exc).__name__}: {detail}",
                "hint": f"Is Kafka reachable at {settings.kafka_bootstrap}?",
            }

    TOOLS[func.__name__] = wrapper
    return wrapper


@functools.lru_cache(maxsize=1)
def _admin() -> AdminClient:
    """One shared AdminClient. Tests replace this function with a mock."""
    # log_level 0: connection failures already come back as error dicts. Without this,
    # librdkafka prints a reconnect message to stderr every second.
    return AdminClient(kafka_client_config(log_level=0))


def _timeout() -> float:
    return settings.kafka_timeout_s


# ---------------------------------------------------------------------------
# Pure helpers (no Kafka calls, easy to unit test)
# ---------------------------------------------------------------------------

def calculate_partition_lag(committed: int | None, low: int, high: int) -> int:
    """Messages the group still has to read on one partition.

    lag = high watermark - committed offset.
    - No committed offset: the group starts from the earliest retained message
      (auto.offset.reset=earliest), so every retained message counts: high - low.
    - Committed offset below the low watermark means retention already deleted
      those messages, so we can only count from low.
    """
    if committed is None:
        return max(high - low, 0)
    return max(high - max(committed, low), 0)


def _is_under_replicated(replicas: list[int], isrs: list[int]) -> bool:
    # A partition is under-replicated when some replicas have fallen out of the in-sync set.
    return len(isrs) < len(replicas)


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------

@kafka_tool
def list_topics() -> dict[str, Any]:
    """Topic names with partition count and replication factor (internal topics hidden)."""
    metadata = _admin().list_topics(timeout=_timeout())
    topics = []
    for name, topic in sorted(metadata.topics.items()):
        if name.startswith("__"):  # __consumer_offsets and other internal topics
            continue
        partitions = list(topic.partitions.values())
        replication_factor = len(partitions[0].replicas) if partitions else 0
        topics.append(
            {
                "topic": name,
                "partitions": len(partitions),
                "replication_factor": replication_factor,
            }
        )
    return {"topics": topics}


@kafka_tool
def describe_topic(topic: str) -> dict[str, Any]:
    """Per-partition leader, replicas, in-sync replicas and under-replication."""
    metadata = _admin().list_topics(topic=topic, timeout=_timeout())
    topic_md = metadata.topics.get(topic)
    if topic_md is None or topic_md.error is not None:
        return {"tool": "describe_topic", "error": f"Topic '{topic}' not found"}

    partitions = []
    for pid, p in sorted(topic_md.partitions.items()):
        partitions.append(
            {
                "partition": pid,
                "leader": p.leader,
                "replicas": list(p.replicas),
                "in_sync_replicas": list(p.isrs),
                "under_replicated": _is_under_replicated(p.replicas, p.isrs),
            }
        )
    return {
        "topic": topic,
        "partitions": partitions,
        "under_replicated_count": sum(1 for p in partitions if p["under_replicated"]),
    }


@kafka_tool
def list_consumer_groups() -> dict[str, Any]:
    """All consumer group IDs and their state (Stable, Empty, PreparingRebalance, ...)."""
    result = _admin().list_consumer_groups(request_timeout=_timeout()).result(timeout=_timeout())
    groups = [
        {"group": g.group_id, "state": _state_name(g.state)}
        for g in sorted(result.valid, key=lambda g: g.group_id)
    ]
    return {"groups": groups}


@kafka_tool
def get_consumer_lag(group: str) -> dict[str, Any]:
    """Per-partition committed offset, high watermark and lag for one group, plus who consumes what."""
    admin = _admin()

    # 1. Group description: state and which member owns which partitions.
    description = admin.describe_consumer_groups([group], request_timeout=_timeout())[group].result(
        timeout=_timeout()
    )
    owner: dict[tuple[str, int], str] = {}
    for member in description.members:
        for tp in member.assignment.topic_partitions:
            owner[(tp.topic, tp.partition)] = member.client_id or member.member_id

    # 2. Committed offsets for the group.
    request = [ConsumerGroupTopicPartitions(group)]
    offsets_result = admin.list_consumer_group_offsets(request, request_timeout=_timeout())[group].result(
        timeout=_timeout()
    )
    committed: dict[tuple[str, int], int | None] = {}
    for tp in offsets_result.topic_partitions:
        committed[(tp.topic, tp.partition)] = None if tp.offset == NO_COMMITTED_OFFSET else tp.offset

    # Topics this group reads = anything it committed to or is assigned.
    topics = sorted({topic for topic, _ in committed} | {topic for topic, _ in owner})
    if not topics:
        return {"tool": "get_consumer_lag", "error": f"Consumer group '{group}' not found or has no offsets"}

    # 3. Every partition of those topics, including ones the group never committed to.
    all_partitions: list[TopicPartition] = []
    for topic in topics:
        topic_md = admin.list_topics(topic=topic, timeout=_timeout()).topics[topic]
        all_partitions += [TopicPartition(topic, pid) for pid in sorted(topic_md.partitions)]

    # 4. Low and high watermarks for those partitions.
    low = _list_offsets(admin, all_partitions, OffsetSpec.earliest())
    high = _list_offsets(admin, all_partitions, OffsetSpec.latest())

    partitions = []
    for tp in all_partitions:
        key = (tp.topic, tp.partition)
        c = committed.get(key)
        partitions.append(
            {
                "topic": tp.topic,
                "partition": tp.partition,
                "committed_offset": c,
                "high_watermark": high[key],
                "lag": calculate_partition_lag(c, low[key], high[key]),
                "consumer": owner.get(key),  # None = no active consumer owns it
            }
        )

    return {
        "group": group,
        "state": _state_name(description.state),
        "members": len(description.members),
        "partitions": partitions,
        "total_lag": sum(p["lag"] for p in partitions),
    }


@kafka_tool
def cluster_health() -> dict[str, Any]:
    """Broker count, controller, under-replicated partitions and lagging groups."""
    metadata = _admin().list_topics(timeout=_timeout())

    under_replicated = []
    for name, topic in metadata.topics.items():
        for pid, p in topic.partitions.items():
            if _is_under_replicated(p.replicas, p.isrs):
                under_replicated.append({"topic": name, "partition": pid})

    groups = list_consumer_groups()
    lagging = []
    group_errors = []
    for g in groups.get("groups", []):
        lag = get_consumer_lag(g["group"])
        if "error" in lag:
            group_errors.append({"group": g["group"], "error": lag["error"]})
        elif lag["total_lag"] > settings.lag_threshold:
            lagging.append({"group": g["group"], "total_lag": lag["total_lag"], "members": lag["members"]})

    return {
        "brokers": len(metadata.brokers),
        "controller_id": metadata.controller_id,
        "under_replicated_partitions": under_replicated,
        "lag_threshold": settings.lag_threshold,
        "lagging_groups": lagging,
        "group_errors": group_errors,
        "error_listing_groups": groups.get("error"),
    }


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _list_offsets(
    admin: AdminClient, partitions: list[TopicPartition], spec: OffsetSpec
) -> dict[tuple[str, int], int]:
    futures = admin.list_offsets({tp: spec for tp in partitions}, request_timeout=_timeout())
    return {(tp.topic, tp.partition): f.result(timeout=_timeout()).offset for tp, f in futures.items()}


def _state_name(state: Any) -> str:
    # confluent-kafka returns an enum (ConsumerGroupState.STABLE); we want "STABLE".
    return getattr(state, "name", str(state))
