package com.aishield.chat.service;

import lombok.RequiredArgsConstructor;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

import java.util.List;
import java.util.UUID;

@Service
@RequiredArgsConstructor
public class VectorSearchService {

    private final JdbcTemplate jdbcTemplate;

    @Value("${rag.top-k}")
    private int topK;

    public List<String> findRelevantChunks(UUID tenantId, String queryEmbedding) {
        String sql = """
                SELECT content FROM document_chunks
                WHERE tenant_id = ?
                ORDER BY embedding::vector <-> CAST(? AS vector)
                LIMIT ?
                """;

        return jdbcTemplate.queryForList(sql, String.class, tenantId, queryEmbedding, topK);
    }
}
