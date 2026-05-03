import logging
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import List, Optional
from app.core.llm.provider import get_llm_response
from app.core.llm.prompt_builder import PromptBuilder
from app.insightlaw import extract_legal_entities, get_insightlaw_service
import json
from datetime import datetime, timezone

logger = logging.getLogger(__name__)
router = APIRouter()

class AnalyzeLawsRequest(BaseModel):
    document_id: str
    text: str
    jurisdiction: Optional[str] = None

class LawReference(BaseModel):
    law_name: str
    section: Optional[str] = None
    article: Optional[str] = None
    context: str
    link: str
    importance: str  # high|medium|low
    category: str    # statute|regulation|case_law|constitutional

class AnalyzeLawsResponse(BaseModel):
    success: bool
    document_id: str
    laws: List[LawReference]
    generated_at: str
    cached: bool

class EntityExtractionRequest(BaseModel):
    document_id: str
    text: str
    enrich: bool = True

class EntityExtractionResponse(BaseModel):
    success: bool
    document_id: str
    entities: list
    total: int
    enriched: bool


@router.post("/analyze", response_model=AnalyzeLawsResponse)
async def analyze_laws(request: AnalyzeLawsRequest):
    """Analyze a legal document and extract relevant laws and statutes via LLM."""
    try:
        # Use the hardened prompt from PromptBuilder
        prompt = PromptBuilder.laws_analysis(request.text, request.jurisdiction)

        # Call LLM
        response_text = await get_llm_response(prompt, temperature=0.3)
        
        # Parse JSON
        import re
        json_match = re.search(r'\[.*\]', response_text, re.DOTALL)
        if json_match:
            laws_data = json.loads(json_match.group(0))
        else:
            laws_data = json.loads(response_text)
            
        laws = [LawReference(**law) for law in laws_data]

        return AnalyzeLawsResponse(
            success=True,
            document_id=request.document_id,
            laws=laws,
            generated_at=datetime.now(timezone.utc).isoformat(),
            cached=False
        )

    except Exception as e:
        logger.error(f"Law analysis failed: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to analyze laws: {str(e)}")


@router.post("/entities", response_model=EntityExtractionResponse)
async def extract_laws_entities(request: EntityExtractionRequest):
    """Extract legal entities from text and enrich via InsightLaw API.
    
    Uses regex-based extraction for Constitution Articles, IPC/BNS Sections,
    and named Acts. Optionally enriches with full text from InsightLaw API.
    """
    try:
        entities = extract_legal_entities(request.text)

        if request.enrich and entities:
            svc = get_insightlaw_service()
            entities = await svc.enrich_all(entities)

        return EntityExtractionResponse(
            success=True,
            document_id=request.document_id,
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
        logger.error(f"Entity extraction failed: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Entity extraction failed: {str(e)}")
