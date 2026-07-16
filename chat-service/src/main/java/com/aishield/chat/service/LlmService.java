package com.aishield.chat.service;

import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import org.springframework.web.client.RestTemplate;

import java.util.Map;

@Slf4j
@Service
@RequiredArgsConstructor
public class LlmService {

    private final RestTemplate restTemplate;

    @Value("${ollama.base-url}")
    private String ollamaBaseUrl;

    @Value("${ollama.chat-model}")
    private String chatModel;

    public String generate(String prompt) {
        Map<String, Object> request = Map.of(
                "model", chatModel,
                "prompt", prompt,
                "stream", false
        );

        Map response = restTemplate.postForObject(
                ollamaBaseUrl + "/api/generate",
                request,
                Map.class
        );

        return (String) response.get("response");
    }
}
