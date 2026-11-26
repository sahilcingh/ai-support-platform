"""Slow consumer: mimics the platform's ingestion-service (DocumentProcessorService).

For each DocumentEvent the real service parses the file with Tika, splits it into
500-word chunks, and makes one Ollama embedding call per chunk, all on a single
listener thread (the @KafkaListener default concurrency is 1). We copy that cost with
sleeps, so with the default rates lag on doc.ingestion grows steadily.

Run a second copy of this script to watch a rebalance spread the 3 partitions.

Run: python -m simulator.slow_consumer --embed-ms 150
"""

from __future__ import annotations

import argparse
import json
import random
import time

from confluent_kafka import Consumer

from app.config import kafka_client_config
from simulator.topics import DOC_INGESTION, INGESTION_GROUP


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parse-ms", type=int, default=100, help="simulated Tika parse time per document")
    parser.add_argument("--embed-ms", type=int, default=150, help="simulated Ollama embedding time per chunk")
    args = parser.parse_args()

    consumer = Consumer(
        kafka_client_config(
            **{
                "group.id": INGESTION_GROUP,
                "client.id": "ingestion-service",
                "auto.offset.reset": "earliest",  # same as the platform's application.yml
            }
        )
    )
    consumer.subscribe([DOC_INGESTION])
    print(f"[{INGESTION_GROUP}] consuming {DOC_INGESTION} slowly. Ctrl+C to stop.")

    done = 0
    try:
        while True:
            msg = consumer.poll(1.0)
            if msg is None:
                continue
            if msg.error():
                print(f"consumer error: {msg.error()}")
                continue

            event = json.loads(msg.value())
            chunks = random.randint(3, 12)  # documents vary in size
            time.sleep(args.parse_ms / 1000)
            time.sleep(chunks * args.embed_ms / 1000)  # one embedding call per chunk

            done += 1
            if done % 10 == 0:
                print(f"processed {done} documents (last: {event['originalFileName']}, {chunks} chunks)")
    except KeyboardInterrupt:
        pass
    finally:
        consumer.close()  # leave the group cleanly so the others rebalance fast


if __name__ == "__main__":
    main()
