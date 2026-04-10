import logging
import os
import json
from typing import List, Dict, Any, Optional

from anthropic import AsyncAnthropic
from sqlalchemy.ext.asyncio import AsyncSession

from memory.profile import MemoryProfile

logger = logging.getLogger(__name__)

LEARNING_PROMPT = """You are analyzing a conversation message from Miloš Milić (CEO, Spawn Solutions) to extract memory-worthy insights about him.

Extract any facts, preferences, patterns, or context that would be useful to remember long-term. Only extract clear, factual insights — not guesses.

Categories:
- professional: work, clients, team, projects
- personal: family, interests, location, health
- goals: short/medium/long-term objectives
- behavior: patterns, triggers, habits
- preference: communication style, formatting, what he likes/dislikes
- context: active situations, ongoing challenges

Respond with a JSON array of objects: [{"key": "...", "value": "...", "category": "...", "confidence": 0.0-1.0}]
If nothing worth remembering, return [].

Message: {message}"""


class PassiveLearner:
    """Extracts and stores memory insights from conversations passively."""

    def __init__(self):
        self.profile = MemoryProfile()
        self.client = AsyncAnthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))
        self.model = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-20250514")

    async def process_message(
        self,
        user_id: int,
        message: str,
        session: AsyncSession,
        min_confidence: float = 0.8,
    ) -> int:
        """
        Passively extract memory insights from a user message.
        Returns number of memories stored.
        """
        if len(message.strip()) < 10:
            return 0

        try:
            response = await self.client.messages.create(
                model=self.model,
                max_tokens=512,
                messages=[{
                    "role": "user",
                    "content": LEARNING_PROMPT.format(message=message[:1000])
                }]
            )

            raw = response.content[0].text.strip()
            # Parse JSON array
            if raw.startswith("["):
                entries = json.loads(raw)
            else:
                return 0

            stored = 0
            for entry in entries:
                confidence = entry.get("confidence", 0)
                if confidence >= min_confidence:
                    # Check if entry already exists with higher confidence
                    existing = await self.profile.get(user_id, entry["key"], session)
                    
                    # Only store if new or higher/equal confidence than existing
                    if existing is None:
                        should_store = True
                    else:
                        # Get existing confidence from database
                        from sqlalchemy import select
                        from db.models import MemoryProfile as MemoryProfileModel
                        result = await session.execute(
                            select(MemoryProfileModel).where(
                                MemoryProfileModel.user_id == user_id,
                                MemoryProfileModel.key == entry["key"]
                            )
                        )
                        existing_row = result.scalar_one_or_none()
                        existing_confidence = existing_row.confidence if existing_row else 0
                        should_store = confidence >= existing_confidence

                    if should_store:
                        await self.profile.upsert(
                            user_id=user_id,
                            key=entry["key"],
                            value=entry["value"],
                            session=session,
                            category=entry.get("category", "context"),
                            confidence=confidence,
                            source="passive_learning",
                        )
                        stored += 1

            if stored:
                logger.info(f"Stored {stored} memory insights for user {user_id}")
            return stored

        except Exception as e:
            logger.error(f"Passive learning failed: {e}")
            return 0

    async def process_explicit(
        self,
        user_id: int,
        key: str,
        value: str,
        session: AsyncSession,
        category: str = "context",
    ) -> None:
        """Store an explicitly stated memory (e.g. 'remember that I...')."""
        await self.profile.upsert(
            user_id=user_id,
            key=key,
            value=value,
            session=session,
            category=category,
            confidence=1.0,
            source="explicit",
        )
        logger.info(f"Stored explicit memory: {key} for user {user_id}")
