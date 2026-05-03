import re
import logging
from collections import Counter
from typing import List, Optional

from app.core.embeddings import get_embedding_service
from app.core.vector_db import get_vector_db
from app.db.connection import get_db

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Hybrid Scoring Configuration
# ---------------------------------------------------------------------------
HYBRID_WEIGHTS = {
    "cosine": 0.6,
    "keyword": 0.3,
    "position": 0.1,
}
SCORE_THRESHOLD = 0.55  # Drop results below this final hybrid score


def _tokenize(text: str) -> List[str]:
    """Simple whitespace + lowercase tokenizer for keyword matching."""
    return re.findall(r"[a-z0-9]+", text.lower())


def _keyword_score(query_tokens: List[str], chunk_text: str) -> float:
    """Compute keyword overlap score between query and chunk.
    
    Uses term-frequency overlap: count of query tokens found in chunk
    divided by total query tokens. Returns 0.0–1.0.
    """
    if not query_tokens:
        return 0.0
    chunk_tokens = Counter(_tokenize(chunk_text))
    matches = sum(1 for t in query_tokens if chunk_tokens.get(t, 0) > 0)
    return matches / len(query_tokens)


def _position_weight(metadata: dict) -> float:
    """Compute position weight — earlier chunks in a document get a boost.
    
    Uses chunk_index from metadata. First chunk = 1.0, decays by 0.01 per index.
    Minimum weight is 0.5.
    """
    idx = metadata.get("chunk_index", 0)
    return max(0.5, 1.0 - (idx * 0.01))


def _compute_hybrid_score(
    raw_cosine: float,
    query_tokens: List[str],
    chunk_text: str,
    metadata: dict,
) -> dict:
    """Compute the hybrid score and return all sub-scores."""
    kw = _keyword_score(query_tokens, chunk_text)
    pos = _position_weight(metadata)

    final = (
        HYBRID_WEIGHTS["cosine"] * raw_cosine
        + HYBRID_WEIGHTS["keyword"] * kw
        + HYBRID_WEIGHTS["position"] * pos
    )

    return {
        "final_score": round(final, 4),
        "raw_cosine": round(raw_cosine, 4),
        "keyword_score": round(kw, 4),
        "position_weight": round(pos, 4),
    }


async def search_documents(
    query: str,
    document_id: Optional[str] = None,
    top_k: int = 5,
) -> List[dict]:
    """Search for relevant document chunks using hybrid scoring.

    Pipeline:
      1. Embed the query
      2. Retrieve candidates from ChromaDB (2× top_k for headroom)
      3. Compute hybrid scores (cosine + keyword + position)
      4. Filter by SCORE_THRESHOLD
      5. Sort and return top_k results
    """
    db = get_db()

    # Step 1: Embed the query
    embedding_svc = get_embedding_service()
    query_embedding = await embedding_svc.encode_query(query)

    # Step 2: Retrieve candidates from vector store
    vector_db = get_vector_db()
    where_filter = {"document_id": document_id} if document_id else None
    candidates = vector_db.search(query_embedding, top_k=top_k, where_filter=where_filter)

    # Step 3: Compute hybrid scores
    query_tokens = _tokenize(query)
    scored = []
    for r in candidates:
        scores = _compute_hybrid_score(
            raw_cosine=r["raw_cosine"],
            query_tokens=query_tokens,
            chunk_text=r["text"],
            metadata=r["metadata"],
        )
        scored.append({**r, **scores})

    # Step 4: Threshold filtering
    filtered = [s for s in scored if s["final_score"] >= SCORE_THRESHOLD]

    # Step 5: Sort by final_score descending and limit to top_k
    filtered.sort(key=lambda x: x["final_score"], reverse=True)
    top_results = filtered[:top_k]

    # Enrich results with document info from MongoDB
    formatted = []
    for r in top_results:
        doc_id = r["metadata"].get("document_id")
        text = r["text"]

        # Get document info from MongoDB
        doc_info = await db.documents.find_one({"documentId": doc_id}) if doc_id else None

        formatted.append({
            "text": text,
            "score": r["final_score"],
            "raw_cosine": r["raw_cosine"],
            "keyword_score": r["keyword_score"],
            "position_weight": r["position_weight"],
            "documentId": doc_id,
            "chunk_index": r["metadata"].get("chunk_index", 0),
            "filename": doc_info.get("filename", "Unknown") if doc_info else "Unknown",
            "snippet": text[:200] + "..." if len(text) > 200 else text,
        })

    logger.info(
        f"Search '{query[:50]}' → {len(candidates)} candidates, "
        f"{len(filtered)} passed threshold ({SCORE_THRESHOLD}), "
        f"returning {len(formatted)}"
    )
    return formatted
