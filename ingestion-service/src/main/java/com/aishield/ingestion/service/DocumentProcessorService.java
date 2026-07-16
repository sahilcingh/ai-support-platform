package com.aishield.ingestion.service;

import com.aishield.ingestion.config.KafkaTopicConfig;
import com.aishield.ingestion.dto.DocumentEvent;
import com.aishield.ingestion.entity.Document;
import com.aishield.ingestion.entity.DocumentChunk;
import com.aishield.ingestion.entity.DocumentStatus;
import com.aishield.ingestion.repository.DocumentChunkRepository;
import com.aishield.ingestion.repository.DocumentRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.kafka.annotation.KafkaListener;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;
import java.util.List;

@Slf4j
@Service
@RequiredArgsConstructor
public class DocumentProcessorService {

    private final DocumentRepository documentRepository;
    private final DocumentChunkRepository documentChunkRepository;
    private final TikaParserService tikaParserService;
    private final TextChunkingService textChunkingService;
    private final EmbeddingService embeddingService;

    @KafkaListener(topics = KafkaTopicConfig.DOCUMENT_INGESTION_TOPIC, groupId = "ingestion-group")
    public void processDocument(DocumentEvent event) {
        log.info("Processing document: {}", event.getDocumentId());

        Document document = documentRepository.findById(event.getDocumentId())
                .orElseThrow(() -> new RuntimeException("Document not found: " + event.getDocumentId()));

        try {
            // 1. Mark as processing
            document.setStatus(DocumentStatus.PROCESSING);
            documentRepository.save(document);

            // 2. Extract text with Tika
            String rawText = tikaParserService.extractText(event.getStoragePath());
            log.info("Extracted {} characters from document {}", rawText.length(), event.getDocumentId());

            // 3. Split into chunks
            List<String> chunks = textChunkingService.chunk(rawText);
            log.info("Split into {} chunks", chunks.size());

            // 4. Embed each chunk and save
            for (int i = 0; i < chunks.size(); i++) {
                String chunkText = chunks.get(i);
                String embedding = embeddingService.getEmbedding(chunkText);

                DocumentChunk chunk = DocumentChunk.builder()
                        .documentId(event.getDocumentId())
                        .tenantId(event.getTenantId())
                        .content(chunkText)
                        .embedding(embedding)
                        .chunkIndex(i)
                        .build();

                documentChunkRepository.save(chunk);
                log.debug("Saved chunk {}/{}", i + 1, chunks.size());
            }

            // 5. Mark as completed
            document.setStatus(DocumentStatus.COMPLETED);
            document.setChunkCount(chunks.size());
            document.setProcessedAt(LocalDateTime.now());
            documentRepository.save(document);

            log.info("Document {} processed successfully with {} chunks", event.getDocumentId(), chunks.size());

        } catch (Exception e) {
            log.error("Failed to process document {}: {}", event.getDocumentId(), e.getMessage());
            document.setStatus(DocumentStatus.FAILED);
            document.setErrorMessage(e.getMessage());
            documentRepository.save(document);
        }
    }
}
