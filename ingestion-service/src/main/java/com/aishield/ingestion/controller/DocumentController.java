package com.aishield.ingestion.controller;

import com.aishield.ingestion.dto.DocumentUploadResponse;
import com.aishield.ingestion.service.DocumentService;
import com.aishield.shared.dto.ApiResponse;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.multipart.MultipartFile;

import java.util.List;
import java.util.UUID;

@RestController
@RequestMapping("/api/v1/documents")
@RequiredArgsConstructor
public class DocumentController {

    private final DocumentService documentService;

    @GetMapping
    public ResponseEntity<ApiResponse<List<DocumentUploadResponse>>> listDocuments(
            @RequestParam UUID tenantId) {
        List<DocumentUploadResponse> docs = documentService.listDocuments(tenantId);
        return ResponseEntity.ok(ApiResponse.success(docs));
    }

    @PostMapping("/upload")
    public ResponseEntity<ApiResponse<DocumentUploadResponse>> uploadDocument(
            @RequestParam("file") MultipartFile file,
            @RequestParam("tenantId") UUID tenantId) {

        DocumentUploadResponse response = documentService.uploadDocument(file, tenantId);
        return ResponseEntity
                .status(HttpStatus.ACCEPTED)
                .body(ApiResponse.success(response, "Document uploaded and queued for processing"));
    }

    @GetMapping("/{documentId}")
    public ResponseEntity<ApiResponse<DocumentUploadResponse>> getDocumentStatus(
            @PathVariable UUID documentId,
            @RequestParam UUID tenantId) {

        DocumentUploadResponse response = documentService.getDocumentStatus(documentId, tenantId);
        return ResponseEntity.ok(ApiResponse.success(response));
    }
}
