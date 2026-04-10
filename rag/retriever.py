import logging
from typing import List, Optional, Tuple
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import DocumentChunk, DocumentIndex
from .embedder import Embedder

logger = logging.getLogger(__name__)


class Retriever:
    """pgvector-based semantic search retriever."""

    def __init__(self):
        self.embedder = Embedder()
        self.top_k = int(__import__("os").getenv("RAG_TOP_K", "5"))
        self.similarity_threshold = float(__import__("os").getenv("RAG_SIMILARITY_THRESHOLD", "0.75"))

    async def query(
        self,
        query_text: str,
        session: AsyncSession,
        top_k: Optional[int] = None,
        similarity_threshold: Optional[float] = None,
        folder_filter: Optional[str] = None,
    ) -> List[dict]:
        """
        Semantic search over document chunks using pgvector cosine similarity.
        Returns list of {content, score, document_name, folder_path, chunk_index}.
        """
        k = top_k or self.top_k
        threshold = similarity_threshold or self.similarity_threshold

        # Embed the query
        query_embedding = await self.embedder.embed_text(query_text)
        embedding_str = "[" + ",".join(str(x) for x in query_embedding) + "]"

        # Build query with optional folder filter
        if folder_filter:
            sql = text("""
                SELECT
                    dc.id,
                    dc.content,
                    dc.chunk_index,
                    di.name AS document_name,
                    di.folder_path,
                    1 - (dc.embedding <=> :embedding::vector) AS similarity
                FROM document_chunks dc
                JOIN document_index di ON dc.document_id = di.id
                WHERE di.folder_path ILIKE :folder_filter
                  AND 1 - (dc.embedding <=> :embedding::vector) >= :threshold
                ORDER BY dc.embedding <=> :embedding::vector
                LIMIT :k
            """)
            result = await session.execute(sql, {
                "embedding": embedding_str,
                "folder_filter": f"%{folder_filter}%",
                "threshold": threshold,
                "k": k,
            })
        else:
            sql = text("""
                SELECT
                    dc.id,
                    dc.content,
                    dc.chunk_index,
                    di.name AS document_name,
                    di.folder_path,
                    1 - (dc.embedding <=> :embedding::vector) AS similarity
                FROM document_chunks dc
                JOIN document_index di ON dc.document_id = di.id
                WHERE 1 - (dc.embedding <=> :embedding::vector) >= :threshold
                ORDER BY dc.embedding <=> :embedding::vector
                LIMIT :k
            """)
            result = await session.execute(sql, {
                "embedding": embedding_str,
                "threshold": threshold,
                "k": k,
            })

        rows = result.fetchall()
        results = []
        for row in rows:
            results.append({
                "chunk_id": str(row.id),
                "content": row.content,
                "chunk_index": row.chunk_index,
                "document_name": row.document_name,
                "folder_path": row.folder_path,
                "similarity": float(row.similarity),
            })

        logger.info(f"Retrieved {len(results)} chunks for query (threshold={threshold})")
        return results

    async def get_document_chunks(
        self, document_id: UUID, session: AsyncSession
    ) -> List[dict]:
        """Retrieve all chunks for a specific document, ordered by index."""
        result = await session.execute(
            select(DocumentChunk)
            .where(DocumentChunk.document_id == document_id)
            .order_by(DocumentChunk.chunk_index)
        )
        chunks = result.scalars().all()
        return [
            {
                "chunk_index": c.chunk_index,
                "content": c.content,
                "token_count": c.token_count,
            }
            for c in chunks
        ]

    def format_results_for_context(self, results: List[dict]) -> str:
        """Format retrieval results into a context string for Claude."""
        if not results:
            return "No relevant documents found."

        parts = []
        for i, r in enumerate(results, 1):
            parts.append(
                f"[{i}] {r['document_name']} (relevance: {r['similarity']:.0%})\n"
                f"Path: {r['folder_path']}\n"
                f"{r['content']}\n"
            )
        return "\n---\n".join(parts)
