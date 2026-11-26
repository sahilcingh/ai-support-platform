"""Topic and group names shared by the simulator and the seed script.

They mirror ai-support-platform:
  - doc.ingestion / ingestion-group: real names from the platform's ingestion-service.
  - chat.events / analytics-group: planned feed for the platform's analytics-service stub.
  - audit.logs: a single-partition topic with no consumer.
"""

DOC_INGESTION = "doc.ingestion"
CHAT_EVENTS = "chat.events"
AUDIT_LOGS = "audit.logs"

INGESTION_GROUP = "ingestion-group"
ANALYTICS_GROUP = "analytics-group"

# topic name -> partition count (replication factor is 1: single broker)
TOPICS = {
    DOC_INGESTION: 3,  # same as the platform's KafkaTopicConfig
    CHAT_EVENTS: 3,
    AUDIT_LOGS: 1,
}
