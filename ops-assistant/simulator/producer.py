"""Steady load: simulated document uploads and chat events.

Upload events have the same JSON shape and key as the platform's DocumentService:
key = documentId, value = DocumentEvent, header __TypeId__ set by Spring's JsonSerializer.

Run: python -m simulator.producer --uploads-per-sec 2 --chats-per-sec 10
"""

from __future__ import annotations

import argparse
import json
import random
import time
import uuid

from confluent_kafka import Producer

from app.config import kafka_client_config
from simulator.topics import AUDIT_LOGS, CHAT_EVENTS, DOC_INGESTION

TENANTS = [str(uuid.UUID(int=i)) for i in (1, 2, 3)]  # fixed IDs so the data is reproducible
FILES = ["refund-policy.pdf", "shipping-faq.pdf", "warranty.docx", "pricing.pdf", "onboarding-guide.pdf"]
MIME = {"pdf": "application/pdf", "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}


def document_event() -> tuple[str, dict]:
    doc_id = str(uuid.uuid4())
    tenant = random.choice(TENANTS)
    name = random.choice(FILES)
    event = {
        "documentId": doc_id,
        "tenantId": tenant,
        "storagePath": f"/tmp/aishield-uploads/{tenant}/{uuid.uuid4()}_{name}",
        "originalFileName": name,
        "mimeType": MIME[name.rsplit(".", 1)[1]],
    }
    return doc_id, event


def chat_event() -> tuple[str, dict]:
    session = str(uuid.uuid4())
    confidence = round(random.uniform(0.3, 1.0), 2)
    event = {
        "sessionId": session,
        "tenantId": random.choice(TENANTS),
        "confidence": confidence,
        # Same rule as the platform's chat-service: escalate below 0.7.
        "escalated": confidence < 0.7,
        "timestamp": int(time.time() * 1000),
    }
    return session, event


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--uploads-per-sec", type=float, default=2.0)
    parser.add_argument("--chats-per-sec", type=float, default=10.0)
    args = parser.parse_args()

    producer = Producer(kafka_client_config())
    tick = 0.1  # loop every 100 ms and send a fractional share of each rate
    upload_credit = chat_credit = 0.0
    sent = 0
    print(f"Producing {args.uploads_per_sec} uploads/s and {args.chats_per_sec} chats/s. Ctrl+C to stop.")

    try:
        while True:
            upload_credit += args.uploads_per_sec * tick
            chat_credit += args.chats_per_sec * tick

            while upload_credit >= 1:
                key, event = document_event()
                producer.produce(
                    DOC_INGESTION,
                    key=key,
                    value=json.dumps(event),
                    headers={"__TypeId__": "com.aishield.ingestion.dto.DocumentEvent"},
                )
                producer.produce(AUDIT_LOGS, value=json.dumps({"action": "DOCUMENT_UPLOADED", **event}))
                upload_credit -= 1
                sent += 1

            while chat_credit >= 1:
                key, event = chat_event()
                producer.produce(CHAT_EVENTS, key=key, value=json.dumps(event))
                chat_credit -= 1
                sent += 1

            producer.poll(0)  # serve delivery callbacks without blocking
            if sent and sent % 100 == 0:
                print(f"sent {sent} messages")
            time.sleep(tick)
    except KeyboardInterrupt:
        pass
    finally:
        producer.flush(5)


if __name__ == "__main__":
    main()
