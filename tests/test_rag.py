"""
RAG pipeline tests.
Run with: pytest tests/test_rag.py -v
"""
import pytest
from unittest.mock import AsyncMock, MagicMock, patch


class TestEmbedder:
    @pytest.mark.asyncio
    async def test_embed_text_returns_1536_dims(self):
        from rag.embedder import Embedder
        embedder = Embedder()
        with patch.object(embedder.client.embeddings, "create", new_callable=AsyncMock) as mock_create:
            mock_create.return_value = MagicMock(
                data=[MagicMock(embedding=[0.1] * 1536)]
            )
            result = await embedder.embed_text("test query")
            assert len(result) == 1536

    @pytest.mark.asyncio
    async def test_embed_batch(self):
        from rag.embedder import Embedder
        embedder = Embedder()
        texts = ["doc one", "doc two", "doc three"]
        with patch.object(embedder.client.embeddings, "create", new_callable=AsyncMock) as mock_create:
            mock_create.return_value = MagicMock(
                data=[MagicMock(embedding=[0.1] * 1536) for _ in texts]
            )
            results = await embedder.embed_batch(texts)
            assert len(results) == 3
            assert all(len(r) == 1536 for r in results)


class TestExtractor:
    def test_extract_text_plain(self):
        from rag.extractor import Extractor
        extractor = Extractor()
        content = "Hello world. This is a plain text document."
        result = extractor.extract_plain_text(content)
        assert "Hello world" in result

    def test_chunk_text(self):
        from rag.extractor import Extractor
        extractor = Extractor()
        # 1000 word text
        long_text = " ".join(["word"] * 1000)
        chunks = extractor.chunk_text(long_text, max_tokens=100, overlap=10)
        assert len(chunks) > 1
        # Each chunk should be non-empty
        assert all(len(c.strip()) > 0 for c in chunks)

    def test_chunk_overlap(self):
        from rag.extractor import Extractor
        extractor = Extractor()
        text = " ".join([f"word{i}" for i in range(200)])
        chunks = extractor.chunk_text(text, max_tokens=50, overlap=10)
        # With overlap, adjacent chunks should share some content
        if len(chunks) >= 2:
            words_first = set(chunks[0].split())
            words_second = set(chunks[1].split())
            overlap = words_first & words_second
            assert len(overlap) > 0


class TestRetriever:
    @pytest.mark.asyncio
    async def test_retriever_returns_ranked_results(self):
        from rag.retriever import Retriever
        retriever = Retriever()
        mock_session = AsyncMock()

        # Mock DB result rows
        mock_rows = [
            MagicMock(
                id="uuid1",
                content="Herald contract signed in 2025",
                chunk_index=0,
                document_name="Herald_Contract.pdf",
                folder_path="Contracts",
                similarity=0.92,
            ),
            MagicMock(
                id="uuid2",
                content="Payment terms: net 30",
                chunk_index=1,
                document_name="Herald_Contract.pdf",
                folder_path="Contracts",
                similarity=0.85,
            ),
        ]
        mock_result = MagicMock()
        mock_result.fetchall.return_value = mock_rows
        mock_session.execute = AsyncMock(return_value=mock_result)

        with patch.object(retriever.embedder, "embed_text", new_callable=AsyncMock) as mock_embed:
            mock_embed.return_value = [0.1] * 1536
            results = await retriever.query("Herald contract", mock_session)

        assert len(results) == 2
        assert results[0]["similarity"] >= results[1]["similarity"]
        assert results[0]["document_name"] == "Herald_Contract.pdf"

    def test_format_results_for_context(self):
        from rag.retriever import Retriever
        retriever = Retriever()
        results = [
            {
                "chunk_id": "1",
                "content": "Contract terms...",
                "chunk_index": 0,
                "document_name": "Contract.pdf",
                "folder_path": "Contracts",
                "similarity": 0.91,
            }
        ]
        context = retriever.format_results_for_context(results)
        assert "Contract.pdf" in context
        assert "Contract terms" in context
        assert "91%" in context

    def test_empty_results_message(self):
        from rag.retriever import Retriever
        retriever = Retriever()
        context = retriever.format_results_for_context([])
        assert "No relevant documents" in context
