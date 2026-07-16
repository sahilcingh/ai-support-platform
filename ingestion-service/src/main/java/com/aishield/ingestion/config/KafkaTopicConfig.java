package com.aishield.ingestion.config;

import org.apache.kafka.clients.admin.NewTopic;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.kafka.config.TopicBuilder;

@Configuration
public class KafkaTopicConfig {

    public static final String DOCUMENT_INGESTION_TOPIC = "doc.ingestion";

    @Bean
    public NewTopic documentIngestionTopic() {
        return TopicBuilder.name(DOCUMENT_INGESTION_TOPIC)
                .partitions(3)
                .replicas(1)
                .build();
    }
}
