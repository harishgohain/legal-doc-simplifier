"""RAG Search Pipeline for document Q&A."""

from app.features.search.search_service import search_documents
from app.core.llm.provider import get_llm_response
from app.core.llm.prompt_builder import PromptBuilder


class SearchPipeline:
    """End-to-end RAG pipeline with hybrid scoring and citation tracking."""
    
    async def query(self, query: str, document_id: str | None = None) -> dict:
        """Execute full RAG pipeline.
        
        Steps:
          1. Retrieve relevant context via hybrid-scored search
          2. Build context string with chunk citations
          3. Generate response with LLM
        """
        # Step 1: Retrieve relevant context (already hybrid-scored & threshold-filtered)
        results = await search_documents(query, document_id, top_k=5)
        
        # If no results pass the threshold, skip the LLM
        if not results:
            return {
                "answer": "Not found in document.",
                "sources": [],
                "query": query,
                "no_context": True,
            }
        
        # Step 2: Build context string with chunk citations
        context_parts = []
        for i, r in enumerate(results):
            chunk_label = f"[Chunk {i + 1} | {r.get('filename', 'Unknown')} | Score: {r['score']:.2f}]"
            context_parts.append(f"{chunk_label}\n{r['text']}")
        context = "\n\n".join(context_parts)
        
        # Step 3: Generate response with LLM
        prompt = PromptBuilder.chat(context, query)
        answer = await get_llm_response(prompt)
        
        return {
            "answer": answer,
            "sources": results,
            "query": query,
            "no_context": False,
        }


# Singleton instance
search_pipeline = SearchPipeline()
