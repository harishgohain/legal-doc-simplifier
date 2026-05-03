from typing import List
import logging
from app.core.embeddings import get_embedding_service
from app.core.vector_db import get_vector_db

logger = logging.getLogger(__name__)

# Batch size for embedding insertions
EMBED_BATCH_SIZE = 32


async def embed_texts(texts: List[str]) -> List[List[float]]:
    """Embed texts using the core embedding service."""
    svc = get_embedding_service()
    return await svc.encode(texts)


async def embed_query(query: str) -> List[float]:
    """Embed a single query."""
    svc = get_embedding_service()
    return await svc.encode_query(query)


async def store_embeddings(document_id: str, texts: List[str], embeddings: List[List[float]]):
    """Store embeddings in vector database in batches of EMBED_BATCH_SIZE.
    
    Deduplicates first: if chunks already exist for this document_id,
    they are deleted before inserting the new ones.
    """
    db = get_vector_db()

    # Deduplication: remove existing chunks for this document
    if db.has_document(document_id):
        logger.info(f"Removing existing chunks for document {document_id} before re-embedding")
        db.delete_document(document_id)

    ids = [f"{document_id}_{i}" for i in range(len(texts))]
    metadatas = [
        {"document_id": document_id, "chunk_index": i}
        for i in range(len(texts))
    ]

    # Batch insertions for optimal memory usage
    for start in range(0, len(texts), EMBED_BATCH_SIZE):
        end = min(start + EMBED_BATCH_SIZE, len(texts))
        batch_texts = texts[start:end]
        batch_embeddings = embeddings[start:end]
        batch_ids = ids[start:end]
        batch_metadatas = metadatas[start:end]

        db.add_documents(batch_texts, batch_embeddings, batch_ids, batch_metadatas)
        logger.debug(
            f"Stored batch {start // EMBED_BATCH_SIZE + 1} "
            f"({len(batch_texts)} chunks) for document {document_id}"
        )

    logger.info(f"Stored {len(texts)} total chunks for document {document_id}")


async def embed_and_store(document_id: str, texts: List[str]) -> dict:
    """Embed texts and store them with deduplication and batching."""
    if not texts:
        return {"document_id": document_id, "chunks": 0}

    embeddings = await embed_texts(texts)
    await store_embeddings(document_id, texts, embeddings)
    return {"document_id": document_id, "chunks": len(texts)}
