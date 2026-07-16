package com.aishield.chat.repository;

import com.aishield.chat.document.ChatSession;
import org.springframework.data.mongodb.repository.MongoRepository;
import org.springframework.stereotype.Repository;

import java.util.List;
import java.util.UUID;

@Repository
public interface ChatSessionRepository extends MongoRepository<ChatSession, String> {
    List<ChatSession> findByTenantIdAndCustomerId(UUID tenantId, UUID customerId);
}
