package com.aishield.ingestion.dto;

import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;
import java.util.UUID;

@Data @Builder @NoArgsConstructor @AllArgsConstructor
public class DocumentEvent {
    private UUID documentId;
    private UUID tenantId;
    private String storagePath;
    private String originalFileName;
    private String mimeType;
}
