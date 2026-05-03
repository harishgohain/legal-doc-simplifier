"""
InsightLaw API Integration Service.

Provides legal entity extraction from document text and enrichment
via the InsightLaw public API (insightlaw.in).
Includes in-memory caching (TTL 1 hour) and LLM fallback.
"""
import re
import time
import logging
from typing import List, Dict, Optional
from dataclasses import dataclass, field

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/insightlaw", tags=["insightlaw"])

# ---------------------------------------------------------------------------
# Data Models
# ---------------------------------------------------------------------------

@dataclass
class LegalEntity:
    """A legal reference extracted from document text."""
    entity_type: str        # "constitution_article", "ipc_section", "bns_section", "act", "generic"
    identifier: str         # e.g., "138", "21", "NDPS Act"
    raw_match: str          # The exact text matched
    context: str = ""       # Surrounding sentence
    api_text: Optional[str] = None    # Full text from InsightLaw API
    api_source: Optional[str] = None  # API endpoint used
    confidence: float = 1.0


# ---------------------------------------------------------------------------
# Entity Extraction Patterns
# ---------------------------------------------------------------------------

LEGAL_PATTERNS = [
    # Constitution Articles
    (r"Article\s+(\d+[A-Za-z]*)", "constitution_article"),
    (r"Art\.\s*(\d+[A-Za-z]*)", "constitution_article"),
    # IPC Sections
    (r"(?:Section|Sec\.?|S\.?)\s+(\d+[A-Za-z]*)\s+(?:of\s+)?(?:the\s+)?(?:Indian\s+Penal\s+Code|I\.?P\.?C\.?)", "ipc_section"),
    (r"I\.?P\.?C\.?\s+(?:Section|Sec\.?)?\s*(\d+[A-Za-z]*)", "ipc_section"),
    # BNS Sections (Bharatiya Nyaya Sanhita)
    (r"(?:Section|Sec\.?)\s+(\d+[A-Za-z]*)\s+(?:of\s+)?(?:the\s+)?(?:Bharatiya\s+Nyaya\s+Sanhita|B\.?N\.?S\.?)", "bns_section"),
    (r"B\.?N\.?S\.?\s+(?:Section|Sec\.?)?\s*(\d+[A-Za-z]*)", "bns_section"),
    # Generic Section references (e.g., "Section 138 of the Negotiable Instruments Act")
    (r"(?:Section|Sec\.?)\s+(\d+[A-Za-z]*)\s+of\s+(?:the\s+)?([A-Z][A-Za-z\s]+Act(?:\s*,?\s*\d{4})?)", "act_section"),
    # Named Acts
    (r"((?:Indian\s+)?(?:Penal|Evidence|Contract|Companies|NDPS|POCSO|IT|Information\s+Technology|Consumer\s+Protection|Right\s+to\s+Information)\s+Act(?:\s*,?\s*\d{4})?)", "act"),
    (r"(Negotiable\s+Instruments\s+Act(?:\s*,?\s*\d{4})?)", "act"),
    (r"(Code\s+of\s+(?:Civil|Criminal)\s+Procedure(?:\s*,?\s*\d{4})?)", "act"),
    (r"(CrPC|CPC|BNSS)", "act"),
]


def extract_legal_entities(text: str) -> List[LegalEntity]:
    """Extract legal entities (sections, articles, acts) from text using regex."""
    entities = []
    seen = set()

    for pattern, entity_type in LEGAL_PATTERNS:
        for match in re.finditer(pattern, text, re.IGNORECASE):
            raw = match.group(0).strip()
            identifier = match.group(1).strip() if match.lastindex else raw

            # Dedup key
            key = f"{entity_type}:{identifier.lower()}"
            if key in seen:
                continue
            seen.add(key)

            # Extract surrounding context (±100 chars)
            start = max(0, match.start() - 100)
            end = min(len(text), match.end() + 100)
            context = text[start:end].strip()

            entities.append(LegalEntity(
                entity_type=entity_type,
                identifier=identifier,
                raw_match=raw,
                context=context,
            ))

    logger.info(f"Extracted {len(entities)} legal entities from text ({len(text)} chars)")
    return entities


# ---------------------------------------------------------------------------
# InsightLaw API Client with Caching
# ---------------------------------------------------------------------------

class InsightLawService:
    """Client for the InsightLaw public API with TTL caching."""

    API_BASE = "https://insightlaw.in"
    CACHE_TTL = 3600  # 1 hour

    def __init__(self):
        self._cache: Dict[str, tuple] = {}  # key -> (data, timestamp)

    def _cache_get(self, key: str) -> Optional[dict]:
        if key in self._cache:
            data, ts = self._cache[key]
            if time.time() - ts < self.CACHE_TTL:
                return data
            del self._cache[key]
        return None

    def _cache_set(self, key: str, data: dict):
        self._cache[key] = (data, time.time())

    async def _fetch(self, endpoint: str) -> Optional[dict]:
        """Fetch from InsightLaw API with error handling."""
        cache_key = endpoint
        cached = self._cache_get(cache_key)
        if cached is not None:
            return cached

        url = f"{self.API_BASE}{endpoint}"
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(url)
                if resp.status_code == 200:
                    data = resp.json()
                    self._cache_set(cache_key, data)
                    return data
                else:
                    logger.warning(f"InsightLaw API returned {resp.status_code} for {endpoint}")
                    return None
        except Exception as e:
            logger.warning(f"InsightLaw API request failed for {endpoint}: {e}")
            return None

    async def query_constitution_article(self, article_num: str) -> Optional[dict]:
        return await self._fetch(f"/api/constitution/article/{article_num}")

    async def query_ipc_section(self, section_num: str) -> Optional[dict]:
        return await self._fetch(f"/api/ipc/section/{section_num}")

    async def query_bns_section(self, section_num: str) -> Optional[dict]:
        return await self._fetch(f"/api/bns/section/{section_num}")

    async def enrich_entity(self, entity: LegalEntity) -> LegalEntity:
        """Enrich a legal entity with text from the InsightLaw API."""
        data = None

        if entity.entity_type == "constitution_article":
            data = await self.query_constitution_article(entity.identifier)
            entity.api_source = f"/api/constitution/article/{entity.identifier}"
        elif entity.entity_type == "ipc_section":
            data = await self.query_ipc_section(entity.identifier)
            entity.api_source = f"/api/ipc/section/{entity.identifier}"
        elif entity.entity_type == "bns_section":
            data = await self.query_bns_section(entity.identifier)
            entity.api_source = f"/api/bns/section/{entity.identifier}"

        if data:
            entity.api_text = data.get("text") or data.get("content") or str(data)
            entity.confidence = 1.0
        else:
            entity.confidence = 0.5  # Degraded: entity found but API unavailable

        return entity

    async def enrich_all(self, entities: List[LegalEntity]) -> List[LegalEntity]:
        """Enrich all entities with InsightLaw API data."""
        enriched = []
        for entity in entities:
            enriched.append(await self.enrich_entity(entity))
        return enriched


# Singleton
_insightlaw_service = None


def get_insightlaw_service() -> InsightLawService:
    global _insightlaw_service
    if _insightlaw_service is None:
        _insightlaw_service = InsightLawService()
    return _insightlaw_service


# ---------------------------------------------------------------------------
# FastAPI Routes
# ---------------------------------------------------------------------------

class EntityRequest(BaseModel):
    text: str
    enrich: bool = True  # Whether to query InsightLaw API for full text


class EntityResponse(BaseModel):
    entities: list
    total: int
    enriched: bool


@router.post("/entities", response_model=EntityResponse)
async def extract_entities(request: EntityRequest):
    """Extract legal entities from text and optionally enrich via InsightLaw API."""
    try:
        entities = extract_legal_entities(request.text)

        if request.enrich and entities:
            svc = get_insightlaw_service()
            entities = await svc.enrich_all(entities)

        return EntityResponse(
            entities=[
                {
                    "entity_type": e.entity_type,
                    "identifier": e.identifier,
                    "raw_match": e.raw_match,
                    "context": e.context,
                    "api_text": e.api_text,
                    "api_source": e.api_source,
                    "confidence": e.confidence,
                }
                for e in entities
            ],
            total=len(entities),
            enriched=request.enrich,
        )
    except Exception as e:
        logger.error(f"Entity extraction failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Entity extraction failed: {str(e)}")


# Legacy endpoints preserved for backward compatibility

@router.post("/ingest/insightlaw_pdf/")
async def ingest_insightlaw_pdf(pdf_url: str):
    """Download PDF from InsightLaw API, extract text, embed, and store in ChromaDB."""
    import os
    import tempfile
    import pdfplumber
    from sentence_transformers import SentenceTransformer
    import chromadb
    from chromadb.utils import embedding_functions

    chroma_client = chromadb.PersistentClient("../chroma_db")
    embedding_fn = embedding_functions.SentenceTransformerEmbeddingFunction(model_name="all-MiniLM-L6-v2")
    collection = chroma_client.get_or_create_collection("insightlaw_docs", embedding_function=embedding_fn)
    model = SentenceTransformer("all-MiniLM-L6-v2")

    import requests
    response = requests.get(pdf_url)
    response.raise_for_status()
    with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
        tmp.write(response.content)
        tmp_path = tmp.name
    with pdfplumber.open(tmp_path) as pdf:
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    os.remove(tmp_path)
    embedding = model.encode([text])[0]
    doc_id = os.path.basename(pdf_url)
    collection.add(documents=[text], embeddings=[embedding], ids=[doc_id], metadatas=[{"source": pdf_url}])
    return {"status": "success", "doc_id": doc_id}


@router.post("/search/insightlaw/")
async def search_insightlaw(query: str, top_k: int = 5):
    """Cosine similarity search across ingested InsightLaw documents."""
    from sentence_transformers import SentenceTransformer
    import chromadb
    from chromadb.utils import embedding_functions

    chroma_client = chromadb.PersistentClient("../chroma_db")
    embedding_fn = embedding_functions.SentenceTransformerEmbeddingFunction(model_name="all-MiniLM-L6-v2")
    collection = chroma_client.get_or_create_collection("insightlaw_docs", embedding_function=embedding_fn)
    model = SentenceTransformer("all-MiniLM-L6-v2")

    embedding = model.encode([query])[0]
    results = collection.query(query_embeddings=[embedding], n_results=top_k)
    hits = []
    for doc, meta, dist in zip(results["documents"][0], results["metadatas"][0], results["distances"][0]):
        hits.append({"text": doc, "source": meta["source"], "distance": dist})
    return {"results": hits}
