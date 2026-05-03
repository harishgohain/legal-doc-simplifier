import asyncio
import logging
from app.features.search.search_service import search_documents, SCORE_THRESHOLD
from app.core.llm.provider import get_llm_response
from app.core.llm.prompt_builder import PromptBuilder, _truncate_context
from app.db.connection import get_db

logger = logging.getLogger(__name__)


async def chat_with_document(query: str, document_id: str | None = None) -> dict:
    """Chat with document using RAG with hybrid scoring and context guards.
    
    Context Guard: If no search results pass the hybrid score threshold,
    the LLM is bypassed entirely and a "Not found in document" response
    is returned immediately.
    """
    
    # Retrieve relevant context (already hybrid-scored & threshold-filtered)
    results = await search_documents(query, document_id, top_k=5)
    
    # ── Context Guard Layer ──
    # If no results pass the 0.55 threshold, skip the LLM entirely
    if not results:
        logger.info(f"Context guard triggered: no results above {SCORE_THRESHOLD} for query '{query[:80]}'")
        return {
            "answer": "Not found in document.",
            "sources": [],
            "query": query,
            "document_id": document_id,
            "guarded": True,
        }
    
    # Build context from search results with chunk citations
    context_parts = []
    for i, r in enumerate(results):
        chunk_label = f"[Chunk {i + 1} | Source: {r.get('filename', 'Unknown')} | Score: {r['score']:.2f}]"
        context_parts.append(f"{chunk_label}\n{r['text']}")
    
    context = "\n\n".join(context_parts)
    
    # Truncate context to respect token budget
    context = _truncate_context(context)
    
    # Get document info if available
    doc_info = None
    if document_id:
        db = get_db()
        doc_info = await db.documents.find_one({"documentId": document_id})
    
    # Generate response with hardened prompt
    prompt = PromptBuilder.chat(context, query)
    answer = await get_llm_response(prompt, temperature=0.3)
    
    return {
        "answer": answer,
        "sources": results,
        "query": query,
        "document_id": document_id,
        "guarded": False,
    }


async def batch_chat(queries: list, document_id: str | None = None) -> list:
    """Process multiple chat queries in parallel."""
    tasks = [chat_with_document(q, document_id) for q in queries]
    return await asyncio.gather(*tasks, return_exceptions=True)
