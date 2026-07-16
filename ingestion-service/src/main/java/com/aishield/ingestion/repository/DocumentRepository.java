package com.aishield.ingestion.repository;

import com.aishield.ingestion.entity.Document;
import com.aishield.ingestion.entity.DocumentStatus;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;

import java.util.List;
import java.util.UUID;

@Repository
public interface DocumentRepository extends JpaRepository<Document, UUID> {

    List<Document> findByTenantId(UUID tenantId);

    List<Document> findByTenantIdAndStatus(UUID tenantId, DocumentStatus status);

    boolean existsByStoragePathAndTenantId(String storagePath, UUID tenantId);
}
