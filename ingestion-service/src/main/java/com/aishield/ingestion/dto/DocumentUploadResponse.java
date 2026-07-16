package com.aishield.ingestion.dto;

import lombok.Builder;
import lombok.Data;
import java.util.UUID;

@Data @Builder
public class DocumentUploadResponse {
    private UUID documentId;
    private String fileName;
    private String status;
    private String message;
}
