package com.aishield.chat.service;

import com.aishield.chat.document.ChatMessage;
import com.aishield.chat.document.ChatSession;
import com.aishield.chat.dto.ChatRequest;
import com.aishield.chat.dto.ChatResponse;
import com.aishield.chat.repository.ChatMessageRepository;
import com.aishield.chat.repository.ChatSessionRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import java.time.LocalDateTime;
import java.util.List;

@Slf4j
@Service
@RequiredArgsConstructor
public class ChatService {

    private final EmbeddingService embeddingService;
    private final VectorSearchService vectorSearchService;
    private final LlmService llmService;
    private final ChatSessionRepository chatSessionRepository;
    private final ChatMessageRepository chatMessageRepository;

    @Value("${rag.top-k}")
    private int topK;

    @Value("${rag.confidence-threshold}")
    private double confidenceThreshold;

    public ChatResponse chat(ChatRequest request) {
        // 1. Get or create session
        ChatSession session = getOrCreateSession(request);

        // 2. Save customer's question to MongoDB
        chatMessageRepository.save(ChatMessage.builder()
                .sessionId(session.getId())
                .role(ChatMessage.MessageRole.CUSTOMER)
                .content(request.getQuestion())
                .build());

        // 3. Embed the question — turn it into a 768-dim vector
        String questionEmbedding = embeddingService.getEmbedding(request.getQuestion());

        // 4. Search pgvector for the most similar document chunks
        List<String> relevantChunks = vectorSearchService.findRelevantChunks(
                request.getTenantId(), questionEmbedding);

        // 5. Calculate confidence based on how many relevant chunks we found
        double confidence = relevantChunks.isEmpty() ? 0.0
                : (double) relevantChunks.size() / topK;

        // 6. Build the RAG prompt — inject context into the LLM prompt
        String prompt = buildPrompt(request.getQuestion(), relevantChunks);

        // 7. Generate answer from Ollama
        String answer = relevantChunks.isEmpty()
                ? "I'm sorry, I don't have enough information to answer that question."
                : llmService.generate(prompt);

        // 8. Determine if we need to escalate to a human agent
        boolean handoffRequired = confidence < confidenceThreshold;

        // 9. Save AI response to MongoDB
        chatMessageRepository.save(ChatMessage.builder()
                .sessionId(session.getId())
                .role(ChatMessage.MessageRole.AI)
                .content(answer)
                .confidence(confidence)
                .build());

        // 10. If handoff required, escalate the session
        if (handoffRequired) {
            session.setStatus(ChatSession.SessionStatus.ESCALATED);
            session.setUpdatedAt(LocalDateTime.now());
            chatSessionRepository.save(session);
        }

        log.info("Chat response — sessionId: {}, confidence: {}, handoff: {}",
                session.getId(), confidence, handoffRequired);

        return ChatResponse.builder()
                .sessionId(session.getId())
                .answer(answer)
                .confidence(confidence)
                .handoffRequired(handoffRequired)
                .sourceChunks(relevantChunks)
                .build();
    }

    private ChatSession getOrCreateSession(ChatRequest request) {
        if (request.getSessionId() != null) {
            return chatSessionRepository.findById(request.getSessionId())
                    .orElseGet(() -> createNewSession(request));
        }
        return createNewSession(request);
    }

    private ChatSession createNewSession(ChatRequest request) {
        return chatSessionRepository.save(ChatSession.builder()
                .tenantId(request.getTenantId())
                .customerId(request.getCustomerId())
                .build());
    }

    private String buildPrompt(String question, List<String> chunks) {
        StringBuilder context = new StringBuilder();
        for (int i = 0; i < chunks.size(); i++) {
            context.append("Chunk ").append(i + 1).append(": ").append(chunks.get(i)).append("\n\n");
        }

        return """
                You are a helpful customer support AI assistant.
                Use ONLY the following context to answer the question.
                If the context doesn't contain the answer, say you don't know.

                Context:
                %s

                Question: %s

                Answer:""".formatted(context, question);
    }
}
