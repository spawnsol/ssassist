import os
import logging
import time
from typing import List, Optional
import asyncio

import openai

logger = logging.getLogger(__name__)


class Embedder:
    """Generates embeddings for text content using OpenAI."""
    
    def __init__(self):
        self.client = openai.OpenAI(
            api_key=os.getenv("OPENAI_API_KEY")
        )
        self.model = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")
        self.dimensions = int(os.getenv("EMBEDDING_DIMENSIONS", "1536"))
        self.max_tokens = 8191  # Maximum tokens for text-embedding-3-small
        
    async def embed_text(self, text: str) -> List[float]:
        """Generate embedding for a single text."""
        try:
            # Truncate text if too long
            if len(text) > self.max_tokens * 4:  # Rough approximation
                text = text[:self.max_tokens * 4]
            
            response = self.client.embeddings.create(
                model=self.model,
                input=text,
                dimensions=self.dimensions
            )
            
            return response.data[0].embedding
            
        except Exception as e:
            logger.error(f"Failed to generate embedding: {e}")
            # Retry with exponential backoff
            return await self._retry_embed_text(text, 1)
    
    async def embed_batch(self, texts: List[str]) -> List[List[float]]:
        """Generate embeddings for multiple texts (max 100 per request)."""
        if not texts:
            return []
        
        # Split into batches of 100 maximum
        batch_size = min(100, len(texts))
        embeddings = []
        
        for i in range(0, len(texts), batch_size):
            batch = texts[i:i + batch_size]
            batch_embeddings = await self._process_batch(batch)
            embeddings.extend(batch_embeddings)
            
            # Small delay to respect rate limits
            if i + batch_size < len(texts):
                await asyncio.sleep(0.1)
        
        return embeddings
    
    async def _process_batch(self, texts: List[str]) -> List[List[float]]:
        """Process a batch of texts."""
        try:
            # Truncate texts if needed
            processed_texts = []
            for text in texts:
                if len(text) > self.max_tokens * 4:
                    text = text[:self.max_tokens * 4]
                processed_texts.append(text)
            
            response = self.client.embeddings.create(
                model=self.model,
                input=processed_texts,
                dimensions=self.dimensions
            )
            
            return [item.embedding for item in response.data]
            
        except Exception as e:
            logger.error(f"Failed to generate batch embeddings: {e}")
            # Retry with exponential backoff
            return await self._retry_batch(texts, 1)
    
    async def _retry_embed_text(self, text: str, retry_count: int) -> List[float]:
        """Retry single text embedding with exponential backoff."""
        if retry_count > 3:
            logger.error(f"Max retries exceeded for text embedding")
            raise Exception("Embedding failed after maximum retries")
        
        wait_time = (2 ** retry_count) * 1  # 2, 4, 8 seconds
        logger.warning(f"Retrying embedding after {wait_time}s (attempt {retry_count + 1})")
        await asyncio.sleep(wait_time)
        
        try:
            response = self.client.embeddings.create(
                model=self.model,
                input=text,
                dimensions=self.dimensions
            )
            return response.data[0].embedding
        except Exception as e:
            logger.error(f"Retry {retry_count + 1} failed: {e}")
            return await self._retry_embed_text(text, retry_count + 1)
    
    async def _retry_batch(self, texts: List[str], retry_count: int) -> List[List[float]]:
        """Retry batch embedding with exponential backoff."""
        if retry_count > 3:
            logger.error(f"Max retries exceeded for batch embedding")
            # Return empty embeddings to not crash the indexing
            return [[] for _ in texts]
        
        wait_time = (2 ** retry_count) * 1  # 2, 4, 8 seconds
        logger.warning(f"Retrying batch embedding after {wait_time}s (attempt {retry_count + 1})")
        await asyncio.sleep(wait_time)
        
        try:
            processed_texts = []
            for text in texts:
                if len(text) > self.max_tokens * 4:
                    text = text[:self.max_tokens * 4]
                processed_texts.append(text)
            
            response = self.client.embeddings.create(
                model=self.model,
                input=processed_texts,
                dimensions=self.dimensions
            )
            return [item.embedding for item in response.data]
        except Exception as e:
            logger.error(f"Batch retry {retry_count + 1} failed: {e}")
            return await self._retry_batch(texts, retry_count + 1)
    
    def get_embedding_dimension(self) -> int:
        """Get the dimension of embeddings for this model."""
        return self.dimensions


# Compatibility aliases for existing code
EmbeddingService = Embedder