# Distributed AI Support Platform — Interview Notes

---

## What is this project?

A multi-tenant AI-powered customer support platform where businesses upload their documents, and an AI agent answers customer queries using those documents. When the AI isn't confident, it hands off to a live human agent.

**Tech Stack at a glance:**
- Backend: Java 21, Spring Boot 3.3.5, Maven multi-module
- Databases: PostgreSQL (relational + vector), Redis, MongoDB
- Messaging: Apache Kafka
- AI: Ollama (local LLM), pgvector (vector search)
- Frontend: React (dashboard), Flutter (agent mobile app)
- Infrastructure: Docker, AWS (planned)

---

## Architecture — Microservices

The project is split into independent services. Each service:
- Has its own database (no shared DB between services)
- Communicates via REST (sync) or Kafka (async)
- Can be deployed and scaled independently

```
Client → API Gateway (8080)
              ↓
    ┌─────────────────────┐
    │   Auth Service      │ :8081  → PostgreSQL
    │   Ingestion Service │ :8082  → PostgreSQL + pgvector + Kafka
    │   Chat Service      │ :8083  → MongoDB + pgvector
    │   Analytics Service │ :8084  → PostgreSQL
    └─────────────────────┘
              ↓
         Ollama :11434 (local AI)
```

**Interview Q: Why microservices over a monolith?**
Each service can scale independently. If document ingestion is slow, scale only that service. Each team owns one service. Failure in one service doesn't crash the whole system. The tradeoff: more complex deployment and debugging.

---

## Maven Multi-Module Structure

```
New folder/                  ← parent POM (packaging=pom)
├── shared-lib/              ← common code used by all services
├── gateway/                 ← API Gateway
├── auth-service/            ← JWT authentication
├── ingestion-service/       ← document upload + AI processing
├── chat-service/            ← RAG-based Q&A
└── analytics-service/       ← usage metrics
```

**Why multi-module Maven?**
One `mvn install` builds everything. Shared code lives in `shared-lib` and is imported by other modules like any other dependency. No code duplication.

**Interview Q: What is a parent POM?**
The root `pom.xml` with `<packaging>pom</packaging>`. It defines the Spring Boot version, Java version, and common dependency versions in `<dependencyManagement>` so child modules don't repeat versions. Child modules inherit via `<parent>`.

---

## Infrastructure (Docker Compose)

| Container | Port | Purpose |
|---|---|---|
| aishield-postgres | 5433 | Main DB (NOTE: 5432 is used by local Windows PostgreSQL) |
| aishield-redis | 6379 | JWT token blocklist, caching |
| aishield-mongodb | 27017 | Chat conversation logs |
| aishield-zookeeper | 2181 | Kafka cluster coordinator |
| aishield-kafka | 9092 | Async message queue |
| aishield-ollama | 11434 | Local AI model server |

**Why Docker Compose?**
One command (`docker compose up -d`) starts all 6 infrastructure services. No manual installation of PostgreSQL, Redis, etc. The whole team gets identical environments.

---

## Shared Library (`shared-lib`)

### ApiResponse\<T\>
Standard JSON envelope for ALL API responses:
```json
{ "success": true, "message": "...", "data": {...} }
{ "success": false, "error": "..." }
```
**Why?** Frontend always knows what shape to expect. No inconsistent responses across services.

### Exception Hierarchy
```
RuntimeException
  └── BaseException (has statusCode field)
        ├── BusinessException      (400)
        └── ResourceNotFoundException (404)
```
**Why a hierarchy?** The `@RestControllerAdvice` global handler catches `BaseException` and reads `statusCode` to set the HTTP response code automatically. One handler covers all custom exceptions.

### TenantContext (ThreadLocal)
```java
TenantContext.setTenantId(tenantId);  // set at request entry
TenantContext.getTenantId();          // read anywhere in the call
TenantContext.clear();                // MUST clear after request
```
**What is ThreadLocal?**
A variable where each thread has its own independent copy. In a web server, each HTTP request runs on its own thread. Storing tenantId in ThreadLocal means it's available anywhere in that request's call stack without passing it as a parameter everywhere.

**Interview Q: Why must you always call `clear()` on ThreadLocal?**
Web servers reuse threads (thread pool). If you don't clear, the next request on that thread inherits the previous tenant's ID — a serious data leak in a multi-tenant system.

---

## Phase 02 — Auth Service ✅

### Multi-Tenancy
One platform, many businesses (tenants). Each tenant has their own users, documents, and data. Users from TenantA cannot see TenantB's data.

**RBAC Roles:**
- `SUPER_ADMIN` — platform owner, manages all tenants
- `TENANT_ADMIN` — business owner, manages their org
- `AGENT` — support staff who handles live chats
- `CUSTOMER` — end users asking questions

### JWT (JSON Web Tokens)
**What is JWT?**
A self-contained token with three parts: Header.Payload.Signature (Base64 encoded, dot-separated).

The payload contains: `userId`, `email`, `role`, `tenantId`, `expiry`.

**Why JWT over sessions?**
Sessions require storing state on the server (session table/Redis lookup on every request). JWT is stateless — the token contains everything. Any server instance can validate it by checking the signature. Essential for microservices where any instance might handle the request.

**Two-token system:**
- **Access token** (15 min TTL) — sent with every API request in `Authorization: Bearer <token>` header
- **Refresh token** (7 days TTL) — only used to get a new access token when the old one expires

**Why two tokens?**
Short access token TTL limits damage if stolen (expires soon). Long refresh token TTL keeps users logged in. If you only had one long-lived token, a stolen token gives 7 days of access. This design limits the window.

**Interview Q: How does logout work with stateless JWT?**
JWTs can't be "deleted" (they're not stored). On logout, we store the token in Redis with a TTL equal to its remaining expiry time. Every request checks Redis for the blocklist before accepting the token. This is the standard pattern.

### Key Annotations Used
| Annotation | What it does |
|---|---|
| `@SpringBootApplication` | Enables component scan, auto-config, and Spring Boot |
| `@RestController` | Combines `@Controller` + `@ResponseBody` (all methods return JSON) |
| `@RequestMapping` | Base URL path for all methods in the class |
| `@PostMapping` | Maps HTTP POST to a method |
| `@RequiredArgsConstructor` | Lombok: generates constructor for all `final` fields (constructor injection) |
| `@Transactional` | Wraps method in a DB transaction — all-or-nothing |
| `@Value("${property}")` | Injects value from application.yml |
| `@Builder.Default` | Tells Lombok's builder to use the field's initializer value |

### Lombok @Builder gotcha
```java
// WRONG — builder ignores this, sets enabled = false (Java primitive default)
private boolean enabled = true;

// CORRECT
@Builder.Default
private boolean enabled = true;
```
This caused our first bug in auth-service. Always add `@Builder.Default` to fields with initializers when using `@Builder`.

### JPA Key Concepts
- `@Entity` — class maps to a DB table
- `@GeneratedValue(strategy = GenerationType.UUID)` — DB auto-generates UUID primary keys
- `@Enumerated(EnumType.STRING)` — store enum as "PENDING" not 0,1,2 (never use ORDINAL)
- `@ManyToOne(fetch = FetchType.LAZY)` — don't load related entity until accessed (performance)
- `@UniqueConstraint` — database-level uniqueness enforcement

### Spring Data JPA — Derived Queries
Spring reads method names and generates SQL:
```java
findByEmailAndTenant(email, tenant)
// → SELECT * FROM users WHERE email = ? AND tenant_id = ?

existsBySlug(slug)
// → SELECT COUNT(*) > 0 FROM tenants WHERE slug = ?
```
No SQL written by hand for simple queries.

---

## Phase 03 — Ingestion Service 🔧

### The Pipeline
```
PDF uploaded via REST
    → File saved to disk
    → Document record saved (status: PENDING)
    → DocumentEvent published to Kafka
         ↓
    Kafka Consumer receives event
    → Tika extracts text
    → Text split into 500-word chunks (100-word overlap)
    → Each chunk → Ollama API → 768-dim vector
    → Chunk + vector saved to PostgreSQL (pgvector)
    → Document status → COMPLETED
```

### Why Kafka for this pipeline?
**Problem:** Processing a PDF takes 10–30 seconds. You can't block the HTTP request that long.
**Solution:** Upload returns instantly (HTTP 202 Accepted). Kafka delivers the work to a background consumer. If Ollama is down, the message stays in Kafka until it recovers — no data lost.

**Alternatives:** RabbitMQ (simpler, less scalable), SQS (AWS-only), Redis Streams. Kafka is industry standard for event-driven microservices at scale.

**Key Kafka concepts:**
- **Topic** — named channel for messages (like a queue)
- **Partition** — a topic is split for parallelism. We use 3 partitions
- **Consumer Group** — multiple instances of the same service share the load
- **Offset** — Kafka remembers which messages each consumer group has read

### Apache Tika
One API to extract text from 1000+ formats (PDF, Word, Excel, PowerPoint, HTML). Internally uses PDFBox for PDFs, Apache POI for Office files, etc.

```java
BodyContentHandler handler = new BodyContentHandler(-1); // -1 = no char limit
AutoDetectParser parser = new AutoDetectParser();        // detects format automatically
parser.parse(stream, handler, metadata, context);
String text = handler.toString();
```

**Interview Q: Why -1 in BodyContentHandler?**
Default limit is 100,000 chars. A long technical document exceeds this. We remove the limit for document ingestion.

### Text Chunking Strategy
- **Chunk size:** 500 words
- **Overlap:** 100 words between consecutive chunks

**Why overlap?** A concept or sentence that spans a chunk boundary would be split and lose meaning. Overlapping ensures no important content is cut off at the edge of a chunk.

### pgvector
PostgreSQL extension adding a `vector` column type and similarity search operators.

```sql
-- Find 5 most similar chunks to a query vector
SELECT * FROM document_chunks
ORDER BY embedding <-> '[0.1, 0.2, ...]'::vector
LIMIT 5;
```

- `<->` = cosine distance operator (measures angle between vectors)
- Lower distance = more similar meaning
- `HNSW` index = makes this search fast even with millions of vectors

**Why pgvector over a dedicated vector DB (Pinecone, Weaviate)?**
We already have PostgreSQL. Adding pgvector keeps our stack simple — one less database to operate. For a project of this scale, pgvector performs excellently.

### Ollama — Local AI
Runs AI models on your own machine. No API key, no cost, no internet required during demos.

- Model used: `nomic-embed-text` (274MB, produces 768-dim vectors)
- API: `POST http://localhost:11434/api/embeddings`

**Why local AI instead of OpenAI?**
For a resume project: free, works offline, impressive to explain ("I run AI models locally"). For production: OpenAI gives higher quality embeddings but at cost.

### Document Status Flow
```
PENDING → PROCESSING → COMPLETED
                    ↘ FAILED
```
Status is tracked so the frontend can poll and show the user whether their document is ready to be queried.

### Key Design Decisions
1. **`tenantId` stored directly** (not `@ManyToOne`) — ingestion-service doesn't have access to auth-service's `tenants` table. Microservices don't share databases. Store the ID, not the object.
2. **HTTP 202 Accepted** for upload — the work isn't done yet, so 200 OK would be semantically wrong.
3. **Error caught, status set to FAILED** — don't rethrow to Kafka or it retries corrupt files endlessly.

---

## Common Interview Questions

**Q: What is the difference between `@RestController` and `@Controller`?**
`@Controller` returns view names (for server-side HTML rendering). `@RestController` = `@Controller` + `@ResponseBody`, meaning every method automatically serializes the return value to JSON.

**Q: What is constructor injection vs field injection?**
Field injection (`@Autowired` on a field) hides dependencies and breaks unit testing (you can't set the field without Spring). Constructor injection (via `@RequiredArgsConstructor`) makes dependencies explicit, enables testing without Spring, and allows final fields (immutable).

**Q: What is `@Transactional`?**
Wraps a method in a database transaction. All DB operations inside either all succeed (commit) or all fail (rollback). Without it, a crash halfway through a multi-step operation leaves the DB in an inconsistent state.

**Q: What is the difference between SQL and NoSQL?**
SQL (PostgreSQL): structured schema, ACID transactions, relational joins. Best for business data with relationships.
NoSQL (MongoDB): flexible schema, horizontal scaling, document storage. Best for unstructured/variable data like chat logs.
We use both: PostgreSQL for structured data, MongoDB for chat history.

**Q: Why Redis for JWT blocklist instead of PostgreSQL?**
Redis is an in-memory store — reads/writes are microseconds vs milliseconds for PostgreSQL. Every single API request checks the blocklist, so it must be extremely fast. Redis also natively supports TTL (auto-expiry), which is exactly what we need for tokens.

**Q: What is idempotency and why does it matter in Kafka consumers?**
Idempotency means processing the same message twice produces the same result as processing it once. Kafka may redeliver messages (e.g., after a consumer crash). Our consumer should check if a document was already processed before reprocessing it.

---

### Bugs We Hit and Why — Important for Interviews

**Bug 1: Hibernate can't bind String to vector(768) column**
When JPA generates `INSERT INTO document_chunks ... VALUES (?)`, PostgreSQL can't implicitly cast the JDBC `?` parameter to `vector` type in prepared statements. Fix: store as `TEXT` column, cast explicitly to `::vector` only in native similarity search queries.

**Bug 2: @Transactional on @KafkaListener kills error handling**
When `@Transactional` wraps the entire Kafka listener method (including external HTTP calls to Ollama), any exception during processing marks the whole JPA transaction for rollback — including the `catch` block's FAILED status save. Result: document stays permanently PENDING with no error recorded. Fix: remove `@Transactional` from the listener; let each DB save be its own operation.

**Interview Q: Can you explain a production bug you debugged?**
Use Bug 2 above — explains Kafka, JPA transactions, and the importance of not mixing transaction boundaries with external I/O.

---

---

## Phase 04 — Chat Service (RAG) ✅

### The RAG Flow (Retrieval-Augmented Generation)

**Problem RAG solves:** LLMs only know their training data. They can't answer questions about your company's documents.

**RAG in 3 steps:**
1. **Retrieve** — embed the customer's question → find top-K most similar document chunks from pgvector
2. **Augment** — inject those chunks into the LLM prompt as context
3. **Generate** — LLM answers based on YOUR data, not its training

```
Customer question
    → embed question (Ollama nomic-embed-text → 768-dim vector)
    → pgvector similarity search (top-5 matching chunks)
    → build prompt: "Context: [chunks]. Question: [?]. Answer:"
    → Ollama llama3.2:1b generates grounded answer
    → confidence score calculated
    → if confidence < 0.7 → escalate to human agent
    → session + messages saved to MongoDB
    → ChatResponse returned
```

**Interview Q: What is RAG and why do all AI products use it?**
RAG lets you use a general LLM to answer questions about specific private data without fine-tuning (which is expensive). Every AI product that references your documents — ChatGPT with files, NotionAI, Cursor — uses RAG. The LLM acts as the reasoning engine; your vector DB acts as the memory.

### MongoDB — Why Here?

Chat history is variable-length, nested, and doesn't need relational joins. MongoDB's document model fits perfectly:
- Each `ChatSession` is a document with metadata
- Each `ChatMessage` is a document linked by `sessionId`
- No schema migrations when we add new message fields

We use two databases in one system:
- **PostgreSQL** for structured business data (users, tenants, documents)
- **MongoDB** for unstructured/variable data (chat logs)

**Interview Q: Why not just use PostgreSQL for chat history?**
You could — but you'd need a sessions table and a messages table with a foreign key. MongoDB's document model is a more natural fit for conversation history and scales horizontally better for high write volumes (many simultaneous chats).

### Spring Data MongoDB vs Spring Data JPA

They share the same interface pattern:
```java
// JPA
interface UserRepository extends JpaRepository<User, UUID> {}

// MongoDB
interface ChatSessionRepository extends MongoRepository<ChatSession, String> {}
```
Same `save()`, `findById()`, derived queries. Spring Data abstracts both SQL and NoSQL behind a consistent API.

**Key difference:** MongoDB IDs are `String` (ObjectId hex), not `UUID`. That's why `ChatSession.id` is `String`, not `UUID`.

**Annotation difference:**
- JPA: `@Entity`, `@Table`, `@Column`
- MongoDB: `@Document(collection = "chat_sessions")` — that's it

### JdbcTemplate — Querying Across Services

The `document_chunks` table was created by ingestion-service. In microservices, services don't share entity classes. Chat-service queries it directly with `JdbcTemplate` (raw SQL), not via a JPA repository.

```java
// No DocumentChunk entity needed — just raw SQL
jdbcTemplate.queryForList(sql, String.class, tenantId, embedding, topK);
```

**Why not copy the entity class into chat-service?**
That creates tight coupling between services. If ingestion-service changes the schema, you now have to update two places. Raw JDBC gives us access to the data without the coupling.

### Confidence Score and Human Handoff

```java
double confidence = relevantChunks.isEmpty() ? 0.0
        : (double) relevantChunks.size() / topK;
```

If we asked for 5 chunks but pgvector only returned 2 (rest were too distant), the model is probably guessing. `confidence = 2/5 = 0.4` → below 0.7 threshold → `handoffRequired = true` → session escalated.

**Interview Q: How does your system decide when to escalate to a human?**
Confidence is estimated from retrieval quality — how many relevant chunks we found vs how many we asked for. Low retrieval = the AI is answering from its training data, not your documents = untrustworthy = escalate.

### Ollama — Two Different APIs

| Endpoint | Purpose | Key field |
|---|---|---|
| `POST /api/embeddings` | Text → vector | `"embedding": [0.1, 0.2, ...]` |
| `POST /api/generate` | Prompt → text | `"response": "The answer is..."` |

`stream: false` on `/api/generate` is critical — Ollama defaults to streaming tokens one-by-one. We need the full response at once for a REST API.

### Bug We Hit: MongoDB Auth Failure
`MONGO_INITDB_ROOT_USERNAME` env variables only run on first container initialization. If the volume already existed from a previous run without those vars, auth was never set up — login always failed. Fix: remove auth entirely for local development. For production, the proper fix is to create users via a mongo-init script.

---

## Common Interview Questions

**Q: What is the difference between embeddings and generation?**
Embeddings convert text to numbers (vectors) that capture semantic meaning — similar concepts have similar vectors. Generation takes a text prompt and produces new text. RAG uses embeddings for retrieval and generation for answering.

**Q: What is cosine similarity / why use `<->` in pgvector?**
Cosine similarity measures the angle between two vectors — independent of magnitude. Two sentences with similar meaning will have vectors pointing in the same direction, so small angle = high similarity. `<->` is pgvector's cosine distance operator (lower = more similar).

**Q: What is the confidence threshold and what happens when it's crossed?**
0.7 in our config. When fewer than 70% of the requested chunks are found, we set `handoffRequired: true` and escalate the session to `ESCALATED` status, signaling a human agent should take over. This is the core "live human handoff" feature of the platform.

---

---

## Phase 05 — API Gateway ✅

### What is an API Gateway?

Single entry point for all client traffic. Instead of clients knowing 4 ports (8081, 8082, 8083, 8084), they talk to one: port 8080.

```
Client → localhost:8080 (Gateway)
              ├── /api/v1/auth/**   → localhost:8081 (Auth Service)
              ├── /api/documents/** → localhost:8082 (Ingestion Service)
              ├── /api/chat/**      → localhost:8083 (Chat Service)
              └── /api/analytics/** → localhost:8084 (Analytics Service)
```

**Why a gateway?**
- Single entry point — clients don't need to know about individual services
- JWT validation in ONE place — services behind it trust it's already checked
- Cross-cutting concerns (logging, rate limiting, CORS) configured once

**Interview Q: What is the API Gateway pattern?**
A reverse proxy that sits in front of all microservices. It handles cross-cutting concerns (auth, rate limiting, SSL termination) centrally so individual services stay focused on business logic.

### Spring Cloud Gateway — Reactive (WebFlux)

Important: Spring Cloud Gateway is built on **WebFlux** (Netty, non-blocking), NOT Spring MVC (Tomcat, blocking).

| Spring MVC | Spring WebFlux |
|---|---|
| Blocking I/O, one thread per request | Non-blocking I/O, few threads handle many requests |
| `HttpServletRequest` | `ServerWebExchange` |
| `OncePerRequestFilter` | `GlobalFilter` |
| Returns objects | Returns `Mono<T>` / `Flux<T>` |

**Why reactive for the gateway?** The gateway is pure I/O — it receives requests and forwards them. Reactive/non-blocking handles thousands of concurrent connections with far fewer threads than blocking Spring MVC.

### Mono\<T\> — Reactive Type

`Mono<T>` = a future/promise that emits 0 or 1 item. It represents work that hasn't happened yet.

```java
// Pass request to next filter — returns a Mono<Void>
return chain.filter(exchange);

// Reject request immediately — short-circuit the chain
exchange.getResponse().setStatusCode(HttpStatus.UNAUTHORIZED);
return exchange.getResponse().setComplete();
```

### JwtAuthFilter — GlobalFilter

```java
public class JwtAuthFilter implements GlobalFilter, Ordered {
    public Mono<Void> filter(ServerWebExchange exchange, GatewayFilterChain chain) {
        // 1. Skip public paths (/api/v1/auth/**)
        // 2. Extract Bearer token
        // 3. Validate with jjwt
        // 4. Mutate request — add X-Tenant-Id, X-User-Id, X-User-Role headers
        // 5. Forward to downstream service
    }
}
```

**Why `exchange.getRequest().mutate()`?**
WebFlux requests are immutable. You can't modify them in place. `mutate()` creates a new request with the added headers. Downstream services then read `X-Tenant-Id` instead of parsing the JWT themselves.

**`getOrder() = -1`** — negative order means this filter runs before all Spring Cloud Gateway built-in filters. Auth must happen first.

### Route Configuration (application.yml)

```yaml
spring:
  cloud:
    gateway:
      routes:
        - id: auth-service
          uri: http://localhost:8081
          predicates:
            - Path=/api/v1/auth/**
```

`predicates` = conditions that must be true to match this route. `Path` is the most common — match by URL pattern. The gateway has zero Java controllers — all routing is YAML configuration.

### Bug We Hit: Path Mismatch
Gateway routed `/api/auth/**` but auth-service controller was at `/api/v1/auth`. Result: 403 Forbidden (Spring Security in auth-service blocked the unmatched path). Fix: align the gateway route predicate with the actual controller path.

---

---

## "What Problems Did You Face While Building This Project?"

This is one of the most common interview questions for project-based rounds. Below are the real problems hit during development — each one is a complete story with symptoms, root cause, and fix.

---

### Problem 1: Port Conflict — PostgreSQL wouldn't connect

**Symptom:** Auth service started but threw `password authentication failed for user "aishield"` even with correct credentials.

**What I tried first:** Changed pg_hba.conf to `trust` mode — still failed.

**Root cause:** My Windows machine already had PostgreSQL running on port 5432. Docker was trying to map to the same port. The application was actually connecting to the *local* Windows PostgreSQL, not the Docker container — and that database had no `aishield` user.

**Fix:** Changed Docker PostgreSQL to port 5433 in `docker-compose.yml` and updated all `application.yml` datasource URLs to use port 5433.

**Lesson:** Always check if a port is already in use before assuming a service is misconfigured. `netstat -ano | findstr :5432` would have shown this immediately.

---

### Problem 2: Spring AI dependency not available on Maven Central

**Symptom:** `mvn spring-boot:run` failed with `401 Unauthorized` trying to download Spring AI from `repo.spring.io`. When I removed that repository, Maven couldn't find the artifacts at all.

**Root cause:** Spring AI was hosted on a Spring milestone repository that requires authentication. It was not available on Maven Central at that time.

**Fix:** Removed Spring AI entirely. Replaced it with direct `RestTemplate` calls to Ollama's REST API (`/api/embeddings` and `/api/generate`). This was actually a better design — fewer dependencies, and the code is simpler to explain in an interview.

**Lesson:** External dependencies hosted outside Maven Central can be unreliable. A direct HTTP call to a well-documented REST API is often cleaner than a heavyweight SDK.

---

### Problem 3: Lombok @Builder silently ignored field initializers

**Symptom:** Every registered user had `enabled = false` in the database, causing login to fail with "account disabled."

**Root cause:** The `User` entity had:
```java
private boolean enabled = true;
```
Lombok's `@Builder` ignores field initializers unless you explicitly annotate them with `@Builder.Default`. The builder was setting `enabled` to `false` (Java's default for `boolean`).

**Fix:**
```java
@Builder.Default
private boolean enabled = true;
```

**Lesson:** Lombok's `@Builder` is not equivalent to calling `new User()`. It bypasses field initializers. Any field with a non-zero default MUST have `@Builder.Default` when using `@Builder`.

---

### Problem 4: Documents stuck in PENDING — Hibernate can't bind String to vector type

**Symptom:** Documents were uploaded successfully (HTTP 202), Kafka consumed the event, Tika extracted text, but the document status never changed from PENDING. No ERROR in logs.

**Root cause:** The `DocumentChunk` entity had `@Column(columnDefinition = "vector(768)")`. When JPA generated the `INSERT` prepared statement, it used a JDBC `?` placeholder. PostgreSQL couldn't implicitly cast the JDBC string parameter to `vector` type — the driver threw a type mismatch exception *inside* the Kafka listener, which was silently swallowed.

**Fix:** Changed the column definition to `TEXT`. The embedding is stored as the string `"[0.1, 0.2, ...]"`. In the similarity search query, it's explicitly cast: `embedding::vector <-> CAST(:embedding AS vector)`.

**Lesson:** PostgreSQL pgvector doesn't support implicit JDBC type binding for the `vector` type. Store as TEXT, cast at query time. This is a known limitation not documented in most pgvector tutorials.

---

### Problem 5: @Transactional on @KafkaListener killed error handling

**Symptom:** When Ollama was down, documents stayed permanently PENDING instead of showing FAILED. The catch block that saved the FAILED status was running (log confirmed it), but the database never updated.

**Root cause:** The `processDocument` method had `@Transactional`. When an exception occurred during the Ollama HTTP call, JPA marked the entire transaction for rollback — including the catch block's `document.setStatus(FAILED)` save. So even though the code ran, the DB write was rolled back.

**Fix:** Removed `@Transactional` from the `@KafkaListener` method. Each `documentRepository.save()` call is now its own auto-commit operation.

**Lesson:** Never put `@Transactional` on a `@KafkaListener` that makes external HTTP calls. The transaction boundary should never span I/O to external systems. If the external call fails, you want the DB update in the catch block to succeed independently.

---

### Problem 6: MongoDB authentication failure after container restart

**Symptom:** Chat service threw `MongoCommandException: Authentication failed` on every request, even though `MONGO_INITDB_ROOT_USERNAME` and `MONGO_INITDB_ROOT_PASSWORD` were set in `docker-compose.yml`.

**Root cause:** Docker's `MONGO_INITDB_*` variables only run once — during the very first container initialization on a fresh volume. Since the MongoDB volume had been created earlier (in a previous session without those vars set), MongoDB started without authentication and the credentials were never applied. The volume persisted across container restarts, so re-creating just the container didn't help.

**Fix:** Deleted the MongoDB Docker volume (`docker volume rm infra_mongodb_data`) and recreated the container. For simplicity in local development, removed MongoDB authentication entirely.

**Lesson:** Docker init scripts and environment-based initialization only run on fresh volumes. If you change init configuration, always wipe the volume too.

---

### Problem 7: JWT signature mismatch between Auth Service and API Gateway

**Symptom:** After logging in through the browser (port 8080), every API request returned 401. Gateway logs showed `JWT signature does not match locally computed signature`.

**Root cause:** The auth-service decoded the JWT secret using `HexFormat.of().parseHex(secret)` — treating the secret string as hex-encoded bytes. The gateway used `secret.getBytes(StandardCharsets.UTF_8)` — treating the same string as plain text. These produce completely different byte arrays, so the HMAC signatures never matched even though both used the same secret string from config.

**Fix:** Updated the gateway filter to use `HexFormat.of().parseHex(jwtSecret)` to match auth-service's key derivation exactly.

**Lesson:** When sharing a cryptographic secret across services, the key derivation logic must be identical — not just the secret value. A mismatch in encoding (hex vs UTF-8 bytes) produces completely different keys and is not obvious from the config.

---

### Problem 8: CORS blocking all browser requests to the gateway

**Symptom:** Login from the React app (localhost:5173) to the gateway (localhost:8080) failed with a network error. The browser console showed a CORS preflight `OPTIONS` request being blocked.

**Root cause:** Browsers enforce the same-origin policy. Any request from one origin (5173) to another (8080) first sends an `OPTIONS` preflight to ask if cross-origin requests are allowed. The gateway wasn't handling OPTIONS requests, so the browser blocked the actual request before it was even sent.

**Fix:** Added `globalcors` configuration to the gateway's `application.yml`:
```yaml
spring.cloud.gateway.globalcors.corsConfigurations:
  '[/**]':
    allowedOrigins: "http://localhost:5173"
    allowedMethods: "*"
    allowedHeaders: "*"
```

**Lesson:** CORS is a browser security feature. It only applies to browser-initiated requests — Postman and curl are unaffected. Always configure CORS at the gateway/entry point rather than on each individual service.

---

### Problem 9: Gateway route path didn't match controller path

**Symptom:** Login through the gateway returned 403 Forbidden. Direct call to auth-service on port 8081 worked fine.

**Root cause:** The gateway route predicate was `Path=/api/auth/**` but the `AuthController` was mapped to `@RequestMapping("/api/v1/auth")`. The gateway forwarded the request to the right service but the wrong path — Spring Security in auth-service blocked it because the path didn't match the `permitAll()` rule for `/api/v1/auth/**`.

**Fix:** Updated gateway route predicate to `Path=/api/v1/auth/**`.

**Lesson:** When using an API gateway, keep a consistent URL versioning strategy (`/api/v1/...`) across all services and make sure the gateway predicates exactly match the controller paths.

---

*Last updated: Phase 05 (API Gateway) ✅ COMPLETE + Problems Faced section added*
*Next: Flutter App, AWS*
