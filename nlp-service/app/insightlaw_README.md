# InsightLaw API + ChromaDB Integration

This module provides endpoints for:
- Ingesting PDFs from the InsightLaw API (by URL)
- Ingesting local PDF uploads
- Storing document embeddings in ChromaDB
- Performing cosine similarity search over ingested documents

**Endpoints:**
- `POST /ingest/insightlaw_pdf/` — Ingest a PDF from a URL (InsightLaw API)
- `POST /ingest/local_pdf/` — Ingest a locally uploaded PDF
- `POST /search/insightlaw/` — Search for similar documents using cosine similarity

**Tech stack:**
- FastAPI
- pdfplumber (PDF parsing)
- sentence-transformers (embeddings)
- ChromaDB (vector store)

**Usage:**
- Add the endpoints to your FastAPI app (already included in `main.py`).
- Call the endpoints from your VS Code extension or other clients.

**Note:**
- ChromaDB data is stored in `../chroma_db` relative to this module.
- Embedding model: `all-MiniLM-L6-v2` (can be changed in the code).
