"""Healthy consumer: analytics-group reading chat.events with no artificial delay.

Represents the feed for the platform's planned analytics-service. Its lag should
stay near zero, which gives the agent a healthy group to compare against.

Run: python -m simulator.fast_consumer
"""

from __future__ import annotations

from confluent_kafka import Consumer

from app.config import kafka_client_config
from simulator.topics import ANALYTICS_GROUP, CHAT_EVENTS


def main() -> None:
    consumer = Consumer(
        kafka_client_config(
            **{"group.id": ANALYTICS_GROUP, "client.id": "analytics-service", "auto.offset.reset": "earliest"}
        )
    )
    consumer.subscribe([CHAT_EVENTS])
    print(f"[{ANALYTICS_GROUP}] consuming {CHAT_EVENTS}. Ctrl+C to stop.")

    done = 0
    try:
        while True:
            msg = consumer.poll(1.0)
            if msg is None or msg.error():
                continue
            done += 1
            if done % 500 == 0:
                print(f"processed {done} chat events")
    except KeyboardInterrupt:
        pass
    finally:
        consumer.close()


if __name__ == "__main__":
    main()
