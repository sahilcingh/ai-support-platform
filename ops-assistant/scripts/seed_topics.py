"""Create the simulator's topics. Safe to run more than once.

This is a setup script, not an agent tool: the agent itself never creates anything.

Run: python -m scripts.seed_topics
"""

from __future__ import annotations

from confluent_kafka import KafkaError, KafkaException
from confluent_kafka.admin import AdminClient, NewTopic

from app.config import kafka_client_config
from simulator.topics import TOPICS


def main() -> None:
    admin = AdminClient(kafka_client_config())
    new_topics = [NewTopic(name, num_partitions=parts, replication_factor=1) for name, parts in TOPICS.items()]

    for name, future in admin.create_topics(new_topics, request_timeout=10).items():
        try:
            future.result(timeout=15)
            print(f"created  {name} ({TOPICS[name]} partitions)")
        except KafkaException as exc:
            if exc.args[0].code() == KafkaError.TOPIC_ALREADY_EXISTS:
                print(f"exists   {name}")
            else:
                raise


if __name__ == "__main__":
    main()
