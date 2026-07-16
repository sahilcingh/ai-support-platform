package com.aishield.ingestion.repository;

import com.aishield.ingestion.entity.DocumentChunk;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.stereotype.Repository;

import java.util.List;
import java.util.UUID;

@Repository
public interface DocumentChunkRepository extends JpaRepository<DocumentChunk, UUID> {

    List<DocumentChunk> findByDocumentId(UUID documentId);

    @Query(value = """
            SELECT * FROM document_chunks
            WHERE tenant_id = :tenantId
            ORDER BY embedding <-> CAST(:embedding AS vector)
            LIMIT :limit
            """, nativeQuery = true)
    List<DocumentChunk> findSimilarChunks(
            @Param("tenantId") UUID tenantId,
            @Param("embedding") String embedding,
            @Param("limit") int limit);
}
