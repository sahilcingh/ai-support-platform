# Document ingestion pipeline lag (ai-support-platform)

## Symptoms
- Uploaded documents stay in `PENDING` status for a long time after the upload API returned HTTP 202.
- The `ingestion-group` consumer group shows growing lag on the `doc.ingestion` topic.
- The AI chat answers questions without using recently uploaded documents, because their chunks are not in the vector store yet.

## Likely causes
- **Embedding is the bottleneck.** The ingestion-service makes one embedding call to the local Ollama model per 500-word chunk, so large documents take many sequential calls.
- **Single listener thread.** The `@KafkaListener` on `doc.ingestion` uses the default concurrency of 1, so one thread processes all 3 partitions one message at a time.
- **Bulk uploads.** A tenant uploads many documents at once and the produce rate briefly exceeds what one thread can process.
- **Ollama slow or unavailable.** Model loading, CPU-only inference or a stopped container makes every embedding call slow or fail.
- **Text extraction cost.** Apache Tika parsing of large PDFs adds time before embedding starts.

## What to check
- Lag per partition on `doc.ingestion` for `ingestion-group`, and whether it is still growing.
- Members in `ingestion-group` compared with the 3 partitions of `doc.ingestion`. One member owning all 3 partitions confirms the single-thread bottleneck.
- Documents with status `PENDING` or `FAILED`, and the error message saved on failed documents.
- Ollama container health and embedding response time.

## Safe next steps
- Raise listener concurrency to 3 (one thread per partition), for example `@KafkaListener(..., concurrency = "3")`, or run more ingestion-service instances.
- Batch chunk embeddings or run them in parallel within a document, within what Ollama can handle.
- Add a dead-letter topic for documents that repeatedly fail, so one bad file does not stall a partition.
- Do not skip lag by resetting offsets: every skipped event is a document that never becomes searchable.
