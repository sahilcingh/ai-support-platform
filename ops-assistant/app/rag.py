"""RAG over the runbooks: split by section, embed with Gemini, store and search in Chroma.

Build the index once:  python -m app.rag
Search from code:      search_runbooks("high lag on ingestion-group")
"""

from __future__ import annotations

import functools
from pathlib import Path
from typing import Any

import chromadb

from app.config import settings
from app.llm import GeminiLLM

COLLECTION = "runbooks"


def load_chunks(runbooks_dir: str | None = None) -> list[dict[str, str]]:
    """One chunk per '## ' section, prefixed with the runbook title so each chunk stands alone."""
    chunks = []
    for path in sorted(Path(runbooks_dir or settings.runbooks_dir).glob("*.md")):
        text = path.read_text(encoding="utf-8")
        title = text.splitlines()[0].lstrip("# ").strip()
        for section in text.split("\n## ")[1:]:  # [0] is the title line
            heading = section.splitlines()[0].strip()
            chunks.append(
                {
                    "id": f"{path.name}#{heading}",
                    "source": path.name,
                    "section": heading,
                    "text": f"{title}\n## {section.strip()}",
                }
            )
    return chunks


def _collection() -> chromadb.Collection:
    client = chromadb.PersistentClient(
        path=settings.chroma_path, settings=chromadb.Settings(anonymized_telemetry=False)
    )
    # Cosine distance: we compare direction of embeddings, not their length.
    return client.get_or_create_collection(COLLECTION, metadata={"hnsw:space": "cosine"})


def build_index(llm: GeminiLLM | None = None) -> int:
    """(Re)build the Chroma collection from the runbooks. Returns the number of chunks."""
    llm = llm or GeminiLLM()
    chunks = load_chunks()
    client = chromadb.PersistentClient(
        path=settings.chroma_path, settings=chromadb.Settings(anonymized_telemetry=False)
    )
    # Start fresh, so edited or deleted runbooks never leave stale chunks behind.
    if COLLECTION in [c.name for c in client.list_collections()]:
        client.delete_collection(COLLECTION)
    collection = _collection()
    collection.add(
        ids=[c["id"] for c in chunks],
        documents=[c["text"] for c in chunks],
        metadatas=[{"source": c["source"], "section": c["section"]} for c in chunks],
        embeddings=llm.embed([c["text"] for c in chunks], task_type="RETRIEVAL_DOCUMENT"),
    )
    return len(chunks)


@functools.lru_cache(maxsize=1)
def _default_llm() -> GeminiLLM:
    return GeminiLLM()


def search_runbooks(query: str, k: int = 4, per_source: int = 2) -> dict[str, Any]:
    """Top-k runbook chunks for the query, at most `per_source` from any one runbook.

    The per-source cap stops one general runbook from filling every slot, so a more
    specific runbook (for example the ingestion one) can still be cited.
    """
    try:
        collection = _collection()
        if collection.count() == 0:
            return {"error": "Runbook index is empty. Run: python -m app.rag", "chunks": []}
        query_embedding = _default_llm().embed([query], task_type="RETRIEVAL_QUERY")[0]
        # Fetch extra candidates, then apply the per-source cap.
        result = collection.query(query_embeddings=[query_embedding], n_results=min(k * 3, collection.count()))
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}", "chunks": []}

    chunks: list[dict[str, Any]] = []
    taken: dict[str, int] = {}
    for doc, meta, dist in zip(result["documents"][0], result["metadatas"][0], result["distances"][0]):
        if taken.get(meta["source"], 0) >= per_source:
            continue
        taken[meta["source"]] = taken.get(meta["source"], 0) + 1
        chunks.append(
            {
                "source": meta["source"],
                "section": meta["section"],
                "text": doc,
                "distance": round(dist, 3),  # 0 = identical direction, lower is more relevant
            }
        )
        if len(chunks) == k:
            break
    return {"query": query, "chunks": chunks}


if __name__ == "__main__":
    n = build_index()
    print(f"Indexed {n} runbook sections into {settings.chroma_path}/")
