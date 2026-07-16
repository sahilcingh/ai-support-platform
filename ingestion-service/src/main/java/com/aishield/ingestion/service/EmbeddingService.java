package com.aishield.ingestion.service;

import lombok.RequiredArgsConstructor;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import org.springframework.web.client.RestTemplate;

import java.util.Arrays;
import java.util.List;
import java.util.Map;

@Service
@RequiredArgsConstructor
public class EmbeddingService {

    private final RestTemplate restTemplate;

    @Value("${ollama.base-url}")
    private String ollamaBaseUrl;

    @Value("${ollama.embedding-model}")
    private String embeddingModel;

    public String getEmbedding(String text) {
        Map<String, String> request = Map.of(
                "model", embeddingModel,
                "prompt", text
        );

        Map response = restTemplate.postForObject(
                ollamaBaseUrl + "/api/embeddings",
                request,
                Map.class
        );

        List<Double> embedding = (List<Double>) response.get("embedding");

        String vector = embedding.toString()
                .replace("[", "[")
                .replace("]", "]");

        return vector;
    }
}
