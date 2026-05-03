"""
Prompt Builder for Legal AI tasks.

All prompts enforce strict grounding rules to prevent hallucination.
Context is truncated to MAX_CONTEXT_CHARS to avoid token overflow.
"""

# Approximate max context characters (~6000 tokens ≈ 24000 chars)
MAX_CONTEXT_CHARS = 24000


def _truncate_context(context: str) -> str:
    """Truncate context to stay within token budget."""
    if len(context) <= MAX_CONTEXT_CHARS:
        return context
    return context[:MAX_CONTEXT_CHARS] + "\n\n[...context truncated for token limit...]"


class PromptBuilder:
    """Build prompts for different legal AI tasks with strict grounding."""
    
    @staticmethod
    def chat(context: str, query: str) -> str:
        context = _truncate_context(context)
        return f"""You are a legal document analysis assistant. You MUST follow these rules strictly.

## RULES — READ CAREFULLY:
1. Answer ONLY using information found in the CONTEXT below. Do NOT use any external knowledge.
2. If the answer is NOT in the context, respond EXACTLY with: "Not found in document."
3. Do NOT hallucinate, speculate, or infer anything beyond what is explicitly stated in the context.
4. Cite your sources using [Chunk N] references that match the chunk labels in the context.
5. Be concise but complete. Use legal terminology appropriately.
6. If multiple chunks contain relevant information, synthesize them and cite all relevant chunks.

## CONTEXT:
{context}

## QUESTION:
{query}

## ANSWER (cite chunks, or say "Not found in document." if not present):"""
    
    @staticmethod
    def simplify(text: str) -> str:
        text = _truncate_context(text)
        return f"""Convert this legal text into simple, plain English that anyone can understand.

Rules:
- Preserve all key legal meaning and obligations
- Break complex sentences into shorter ones
- Explain legal jargon in parentheses
- Keep the same structure and order as the original
- Do NOT add information that isn't in the original text

Legal text:
{text}

Plain English explanation:"""
    
    @staticmethod
    def risk_analysis(text: str) -> str:
        text = _truncate_context(text)
        return f"""Analyze this legal document for risks and summarize key concerns.

Rules:
- Only identify risks that are explicitly present or strongly implied in the text
- Do NOT invent risks that aren't supported by the document
- Rate each risk as HIGH, MEDIUM, or LOW
- Provide the specific clause or sentence that creates the risk

Output as a structured list:

Document text:
{text}

Risk Analysis:"""
    
    @staticmethod
    def laws_analysis(text: str, jurisdiction: str | None = None) -> str:
        text = _truncate_context(text)
        jurisdiction_note = f"\nJurisdiction Context: {jurisdiction}" if jurisdiction else ""
        return f"""You are a legal document analysis AI. Extract all legal references from the provided document text.

Instructions:
1. Identify specific laws, statutes, acts, regulations mentioned
2. Note sections, articles, clauses referenced
3. Include brief context (1-2 sentences) from the document
4. Provide official/public legal database links (e.g., indiankanoon.org, law.cornell.edu, legislation.gov.uk)
5. Categorize importance based on document relevance

Output Format - JSON Array:
[
  {{
    "law_name": "Full official name of law/act",
    "section": "Specific section number or name (if mentioned)",
    "article": "Article number (if constitutional)",
    "context": "Exact quote or paraphrase from document",
    "link": "Direct URL to official legal source",
    "importance": "high|medium|low",
    "category": "statute|regulation|case_law|constitutional"
  }}
]

Constraints:
- Only include laws actually mentioned/referenced in text
- Verify links are real legal databases
- Limit to 10 most relevant if many found
- Use null for optional fields not present
- Output ONLY the raw JSON array
{jurisdiction_note}

Document Text (excerpt):
{text[:8000]}"""
