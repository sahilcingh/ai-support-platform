package com.aishield.chat.dto;

import lombok.Data;

import java.util.UUID;

@Data
public class ChatRequest {
    private String question;
    private String sessionId;
    private UUID tenantId;
    private UUID customerId;
}
