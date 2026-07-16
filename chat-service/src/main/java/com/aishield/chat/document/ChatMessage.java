package com.aishield.chat.document;

import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;
import org.springframework.data.annotation.Id;
import org.springframework.data.mongodb.core.mapping.Document;

import java.time.LocalDateTime;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
@Document(collection = "chat_messages")
public class ChatMessage {

    @Id
    private String id;

    private String sessionId;

    private MessageRole role;

    private String content;

    private Double confidence;

    @Builder.Default
    private LocalDateTime timestamp = LocalDateTime.now();

    public enum MessageRole {
        CUSTOMER, AI, AGENT
    }
}
