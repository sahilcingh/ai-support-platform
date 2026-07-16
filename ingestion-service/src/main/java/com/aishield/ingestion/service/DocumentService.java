package com.aishield.ingestion.service;

import com.aishield.ingestion.config.KafkaTopicConfig;
import com.aishield.ingestion.dto.DocumentEvent;
import com.aishield.ingestion.dto.DocumentUploadResponse;
import com.aishield.ingestion.entity.Document;
import com.aishield.ingestion.entity.DocumentStatus;
import com.aishield.ingestion.repository.DocumentRepository;
import com.aishield.shared.exception.ResourceNotFoundException;
import lombok.RequiredArgsConstructor;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.stereotype.Service;
import org.springframework.web.multipart.MultipartFile;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.List;
import java.util.UUID;

@Service
@RequiredArgsConstructor
public class DocumentService {

    private final DocumentRepository documentRepository;
    private final KafkaTemplate<String, DocumentEvent> kafkaTemplate;

    @Value("${storage.upload-dir}")
    private String uploadDir;

    public DocumentUploadResponse uploadDocument(MultipartFile file, UUID tenantId) {
        try {
            // 1. Save file to disk
            Path uploadPath = Paths.get(uploadDir, tenantId.toString());
            Files.createDirectories(uploadPath);
            String fileName = UUID.randomUUID() + "_" + file.getOriginalFilename();
            Path filePath = uploadPath.resolve(fileName);
            Files.copy(file.getInputStream(), filePath);

            // 2. Save document record to DB
            Document document = Document.builder()
                    .tenantId(tenantId)
                    .originalFileName(file.getOriginalFilename())
                    .storagePath(filePath.toString())
                    .mimeType(file.getContentType())
                    .build();
            document = documentRepository.save(document);

            // 3. Publish Kafka event
            DocumentEvent event = DocumentEvent.builder()
                    .documentId(document.getId())
                    .tenantId(tenantId)
                    .storagePath(filePath.toString())
                    .originalFileName(file.getOriginalFilename())
                    .mimeType(file.getContentType())
                    .build();
            kafkaTemplate.send(KafkaTopicConfig.DOCUMENT_INGESTION_TOPIC, document.getId().toString(), event);

            return DocumentUploadResponse.builder()
                    .documentId(document.getId())
                    .fileName(file.getOriginalFilename())
                    .status(DocumentStatus.PENDING.name())
                    .message("File uploaded successfully, processing started")
                    .build();

        } catch (IOException e) {
            throw new RuntimeException("Failed to store file: " + e.getMessage());
        }
    }

    public List<DocumentUploadResponse> listDocuments(UUID tenantId) {
        return documentRepository.findByTenantId(tenantId).stream()
                .map(doc -> DocumentUploadResponse.builder()
                        .documentId(doc.getId())
                        .fileName(doc.getOriginalFileName())
                        .status(doc.getStatus().name())
                        .build())
                .toList();
    }

    public DocumentUploadResponse getDocumentStatus(UUID documentId, UUID tenantId) {
        Document document = documentRepository.findById(documentId)
                .orElseThrow(() -> new ResourceNotFoundException("Document", documentId.toString()));

        return DocumentUploadResponse.builder()
                .documentId(document.getId())
                .fileName(document.getOriginalFileName())
                .status(document.getStatus().name())
                .build();
    }
}
