"""Unit tests for app.kafka_tools. No real Kafka: the AdminClient is mocked."""

from __future__ import annotations

import inspect
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from confluent_kafka import KafkaException, TopicPartition

from app import kafka_tools
from app.kafka_tools import NO_COMMITTED_OFFSET, calculate_partition_lag

# --------------------------------------------------------------------------
# Fake objects shaped like confluent-kafka's results
# --------------------------------------------------------------------------


def done(value):
    """A future that is already resolved."""
    f = MagicMock()
    f.result.return_value = value
    return f


def partition(pid, replicas=(1,), isrs=(1,), leader=1):
    return SimpleNamespace(id=pid, leader=leader, replicas=list(replicas), isrs=list(isrs), error=None)


def topic_md(name, partitions):
    return SimpleNamespace(topic=name, partitions={p.id: p for p in partitions}, error=None)


def cluster_md(topics, brokers=1, controller_id=1):
    return SimpleNamespace(
        topics={t.topic: t for t in topics},
        brokers={i: object() for i in range(1, brokers + 1)},
        controller_id=controller_id,
    )


def make_admin(*, topics, committed, high, low=None, members=None, groups=("ingestion-group",)):
    """Build a mock AdminClient.

    committed: {(topic, partition): offset}  (use NO_COMMITTED_OFFSET for "never committed")
    high/low:  {(topic, partition): watermark}
    members:   list of (client_id, [(topic, partition), ...])
    """
    low = low or {k: 0 for k in high}
    members = members or []
    md = cluster_md(topics)
    admin = MagicMock()

    def list_topics(topic=None, timeout=None):
        if topic is None:
            return md
        return SimpleNamespace(topics={topic: md.topics[topic]} if topic in md.topics else {})

    admin.list_topics.side_effect = list_topics

    admin.list_consumer_groups.return_value = done(
        SimpleNamespace(valid=[SimpleNamespace(group_id=g, state=SimpleNamespace(name="STABLE")) for g in groups])
    )

    description = SimpleNamespace(
        state=SimpleNamespace(name="STABLE"),
        members=[
            SimpleNamespace(
                client_id=cid,
                member_id=f"{cid}-id",
                assignment=SimpleNamespace(topic_partitions=[TopicPartition(t, p) for t, p in tps]),
            )
            for cid, tps in members
        ],
    )
    admin.describe_consumer_groups.side_effect = lambda ids, **kw: {g: done(description) for g in ids}

    committed_result = SimpleNamespace(
        topic_partitions=[TopicPartition(t, p, off) for (t, p), off in committed.items()]
    )
    admin.list_consumer_group_offsets.side_effect = lambda req, **kw: {req[0].group_id: done(committed_result)}

    def list_offsets(request, **kw):
        out = {}
        for tp, spec in request.items():
            # OffsetSpec.earliest() and .latest() print as different reprs; match on the name.
            source = low if "Earliest" in type(spec).__name__ else high
            out[tp] = done(SimpleNamespace(offset=source[(tp.topic, tp.partition)]))
        return out

    admin.list_offsets.side_effect = list_offsets
    return admin


@pytest.fixture
def use_admin(monkeypatch):
    """Install a mock AdminClient for the duration of one test."""

    def install(admin):
        monkeypatch.setattr(kafka_tools, "_admin", lambda: admin)
        return admin

    return install


# --------------------------------------------------------------------------
# Lag calculation (pure function)
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "committed, low, high, expected",
    [
        (90, 0, 100, 10),  # normal: high watermark - committed
        (100, 0, 100, 0),  # fully caught up
        (None, 0, 100, 100),  # never committed: every retained message is unread
        (None, 40, 100, 60),  # never committed, retention already removed 0-39
        (10, 40, 100, 60),  # committed offset was deleted by retention: count from low
        (0, 0, 0, 0),  # empty partition
    ],
)
def test_calculate_partition_lag(committed, low, high, expected):
    assert calculate_partition_lag(committed, low, high) == expected


# --------------------------------------------------------------------------
# get_consumer_lag
# --------------------------------------------------------------------------


def test_get_consumer_lag_per_partition_and_total(use_admin):
    t = "doc.ingestion"
    use_admin(
        make_admin(
            topics=[topic_md(t, [partition(0), partition(1), partition(2)])],
            committed={(t, 0): 50, (t, 1): 80, (t, 2): NO_COMMITTED_OFFSET},
            high={(t, 0): 100, (t, 1): 80, (t, 2): 30},
            members=[("ingestion-service", [(t, 0), (t, 1), (t, 2)])],
        )
    )

    result = kafka_tools.get_consumer_lag("ingestion-group")

    lags = {p["partition"]: p["lag"] for p in result["partitions"]}
    assert lags == {0: 50, 1: 0, 2: 30}
    assert result["total_lag"] == 80
    assert result["members"] == 1
    assert result["partitions"][2]["committed_offset"] is None
    # One consumer owns all three partitions (the platform's concurrency=1 situation).
    assert {p["consumer"] for p in result["partitions"]} == {"ingestion-service"}


def test_get_consumer_lag_includes_partitions_missing_from_commits(use_admin):
    """A partition the group never committed to still counts towards lag."""
    t = "doc.ingestion"
    use_admin(
        make_admin(
            topics=[topic_md(t, [partition(0), partition(1)])],
            committed={(t, 0): 10},  # partition 1 absent entirely
            high={(t, 0): 10, (t, 1): 25},
        )
    )

    result = kafka_tools.get_consumer_lag("ingestion-group")

    assert [p["partition"] for p in result["partitions"]] == [0, 1]
    assert result["total_lag"] == 25
    assert result["partitions"][1]["consumer"] is None  # nobody is assigned to it


def test_get_consumer_lag_unknown_group_returns_error(use_admin):
    use_admin(make_admin(topics=[], committed={}, high={}))

    result = kafka_tools.get_consumer_lag("no-such-group")

    assert "error" in result
    assert "no-such-group" in result["error"]


# --------------------------------------------------------------------------
# Topic and cluster tools
# --------------------------------------------------------------------------


def test_list_topics_hides_internal_topics(use_admin):
    use_admin(
        make_admin(
            topics=[
                topic_md("doc.ingestion", [partition(0), partition(1), partition(2)]),
                topic_md("__consumer_offsets", [partition(0)]),
            ],
            committed={},
            high={},
        )
    )

    result = kafka_tools.list_topics()

    assert result == {"topics": [{"topic": "doc.ingestion", "partitions": 3, "replication_factor": 1}]}


def test_describe_topic_flags_under_replicated(use_admin):
    use_admin(
        make_admin(
            topics=[topic_md("doc.ingestion", [partition(0, replicas=(1, 2), isrs=(1, 2)), partition(1, replicas=(1, 2), isrs=(1,))])],
            committed={},
            high={},
        )
    )

    result = kafka_tools.describe_topic("doc.ingestion")

    assert [p["under_replicated"] for p in result["partitions"]] == [False, True]
    assert result["under_replicated_count"] == 1


def test_describe_unknown_topic_returns_error(use_admin):
    use_admin(make_admin(topics=[], committed={}, high={}))
    assert "error" in kafka_tools.describe_topic("missing")


def test_cluster_health_reports_lagging_group(use_admin, monkeypatch):
    monkeypatch.setattr(kafka_tools.settings, "lag_threshold", 100)
    t = "doc.ingestion"
    use_admin(
        make_admin(
            topics=[topic_md(t, [partition(0), partition(1)])],
            committed={(t, 0): 0, (t, 1): 0},
            high={(t, 0): 300, (t, 1): 200},
            members=[("ingestion-service", [(t, 0), (t, 1)])],
        )
    )

    result = kafka_tools.cluster_health()

    assert result["brokers"] == 1
    assert result["under_replicated_partitions"] == []
    assert result["lagging_groups"] == [{"group": "ingestion-group", "total_lag": 500, "members": 1}]


# --------------------------------------------------------------------------
# Error handling and the read-only guarantee
# --------------------------------------------------------------------------


def test_unreachable_kafka_returns_error_instead_of_raising(use_admin):
    admin = MagicMock()
    admin.list_topics.side_effect = KafkaException("Failed to get metadata: Local: Broker transport failure")
    use_admin(admin)

    for name in ["list_topics", "cluster_health"]:
        result = kafka_tools.TOOLS[name]()
        assert "error" in result
        assert "Broker transport failure" in result["error"]


def test_tools_are_read_only():
    """The agent can only reach these functions, and none of them write to Kafka."""
    assert set(kafka_tools.TOOLS) == {
        "list_topics",
        "describe_topic",
        "list_consumer_groups",
        "get_consumer_lag",
        "cluster_health",
    }

    source = inspect.getsource(kafka_tools)
    forbidden = [
        "create_topics",
        "delete_topics",
        "create_partitions",
        "alter_configs",
        "incremental_alter_configs",
        "alter_consumer_group_offsets",
        "delete_consumer_groups",
        "delete_records",
        "Producer(",
        ".produce(",
        ".commit(",
    ]
    for name in forbidden:
        assert name not in source, f"kafka_tools must stay read-only, found {name}"
