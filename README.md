# Distributed AI Support Platform

A production-grade, multi-tenant AI customer support platform. Businesses upload documents; an AI agent answers customer queries using those documents via RAG (Retrieval-Augmented Generation). When confidence is low, conversations are escalated to live human agents.

## Architecture

```
React Dashboard (5173)
        │
        ▼
API Gateway :8080  ──── JWT Validation (jjwt)
        │
        ├──► Auth Service     :8081  ──► PostgreSQL (users, tenants)
        ├──► Ingestion Service :8082  ──► PostgreSQL + pgvector + Kafka
        └──► Chat Service     :8083  ──► MongoDB (sessions) + pgvector (RAG)

Ollama :11434  ── nomic-embed-text (embeddings) + llama3.2:1b (chat)

Ops Assistant (ops-assistant/) ──► Kafka (read-only) + runbooks (Chroma RAG) + Gemini
```

## Tech Stack

| Layer | Technology |
|---|---|
| Backend | Java 21, Spring Boot 3.3.5, Maven multi-module |
| API Gateway | Spring Cloud Gateway (WebFlux/reactive) |
| Auth | Spring Security, JWT (jjwt 0.12.6), BCrypt |
| Databases | PostgreSQL + pgvector, MongoDB, Redis |
| Messaging | Apache Kafka + Zookeeper |
| AI / ML | Ollama (local LLM), nomic-embed-text, llama3.2:1b |
| Document Parsing | Apache Tika 2.9.2 |
| Frontend | React 18, Vite, Axios, React Router |
| Infrastructure | Docker Compose |
| Ops AI agent | Python 3.12, LangGraph, Gemini, Chroma, confluent-kafka, FastAPI, Streamlit |

## Ops Assistant: AI agent for the Kafka pipeline

[`ops-assistant/`](ops-assistant/) adds an AI operations agent for this platform's document ingestion pipeline. Ask *"Why are uploaded documents stuck in PENDING?"* and it:

- reads live consumer-group lag and partition health through **read-only** Kafka tools,
- finds that `ingestion-group` is lagging on `doc.ingestion` because one `@KafkaListener` thread owns all 3 partitions (default concurrency of 1),
- grounds its explanation in runbooks retrieved with RAG, including one written for this pipeline,
- passes a guard step that rejects any answer containing numbers not found in the tool output.

Built with LangGraph, Gemini, Chroma, FastAPI and Streamlit, with 28 unit tests and an evaluation harness (10/10 tool selection and 10/10 grounded answers on a 10-question set). See the [Ops Assistant README](ops-assistant/README.md) for the architecture, design decisions and quick start.

## Key Features

- **Multi-tenant RBAC** — SUPER_ADMIN, TENANT_ADMIN, AGENT, CUSTOMER roles
- **Async document pipeline** — upload returns instantly; Kafka delivers work to background consumer
- **RAG-based Q&A** — pgvector similarity search + Ollama LLM, fully local
- **Human handoff** — auto-escalates when AI confidence < 70%
- **AI ops agent** — diagnoses Kafka consumer lag and partition health with LangGraph + RAG over runbooks ([ops-assistant](ops-assistant/))
- **Stateless JWT auth** — access token (15min) + refresh token (7 days), Redis blocklist for logout
- **Single entry point** — API Gateway validates JWT once; downstream services trust it

## Services

| Service | Port | Responsibility |
|---|---|---|
| gateway | 8080 | Routing, JWT validation, CORS |
| auth-service | 8081 | Login, register, token refresh |
| ingestion-service | 8082 | Document upload, Tika parsing, vector embedding |
| chat-service | 8083 | RAG chat, session management |

## Quick Start

### Prerequisites
- Java 21
- Maven 3.9+
- Docker Desktop
- Node.js 18+

### 1. Start infrastructure
```bash
docker compose -f infra/docker-compose.yml up -d
```

### 2. Pull AI models
```bash
docker exec aishield-ollama ollama pull nomic-embed-text
docker exec aishield-ollama ollama pull llama3.2:1b
```

### 3. Start backend services
```bash
mvn spring-boot:run -pl auth-service
mvn spring-boot:run -pl ingestion-service
mvn spring-boot:run -pl chat-service
mvn spring-boot:run -pl gateway
```

### 4. Start React dashboard
```bash
cd react-dashboard
npm install
npm run dev
```

Open `http://localhost:5173`

## Document Ingestion Flow

```
PDF Upload (HTTP 202)
    → File saved to disk
    → Document record saved (PENDING)
    → DocumentEvent published to Kafka
         ↓
    Kafka Consumer
    → Apache Tika extracts text
    → Text split into 500-word chunks (100-word overlap)
    → Each chunk → Ollama nomic-embed-text → 768-dim vector
    → Chunk + vector saved to PostgreSQL (pgvector)
    → Document status → COMPLETED
```

## RAG Chat Flow

```
Customer question
    → Embed question (768-dim vector)
    → pgvector similarity search (top-5 chunks)
    → Build prompt with context + question
    → Ollama llama3.2:1b generates answer
    → Confidence = chunks_found / top_k
    → If confidence < 0.7 → escalate to human agent
    → Save session to MongoDB
```

## Notable Design Decisions

- **TEXT column for embeddings** — pgvector's JDBC type binding doesn't support Java String → vector in prepared statements. Stored as TEXT, cast with `::vector` only in native similarity queries.
- **No @Transactional on @KafkaListener** — wrapping Kafka listeners in a JPA transaction causes the catch block's FAILED status update to also roll back. Removed to allow independent DB saves.
- **JWT validation at gateway** — downstream services receive `X-Tenant-Id`, `X-User-Id`, `X-User-Role` headers injected by the gateway filter instead of re-parsing JWT on every service.
- **Port 5433 for Docker PostgreSQL** — local Windows PostgreSQL occupies 5432.
