import logging
from typing import Any, Dict, List, Optional
from datetime import datetime, timezone

from sqlalchemy import select, delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import MemoryProfile as MemoryProfileModel

logger = logging.getLogger(__name__)


class MemoryProfile:
    """Read/write user memory profile from PostgreSQL."""

    CATEGORIES = [
        "professional",
        "personal",
        "goals",
        "behavior",
        "preference",
        "context",
    ]

    async def get(
        self,
        user_id: int,
        key: str,
        session: AsyncSession,
    ) -> Optional[str]:
        """Get a single memory value by key."""
        result = await session.execute(
            select(MemoryProfileModel).where(
                MemoryProfileModel.user_id == user_id,
                MemoryProfileModel.key == key,
            )
        )
        row = result.scalar_one_or_none()
        return row.value if row else None

    async def get_category(
        self,
        user_id: int,
        category: str,
        session: AsyncSession,
    ) -> Dict[str, str]:
        """Get all memory entries for a category."""
        result = await session.execute(
            select(MemoryProfileModel).where(
                MemoryProfileModel.user_id == user_id,
                MemoryProfileModel.category == category,
            )
        )
        rows = result.scalars().all()
        return {r.key: r.value for r in rows}

    async def get_all(
        self,
        user_id: int,
        session: AsyncSession,
    ) -> Dict[str, Dict[str, str]]:
        """Get full profile grouped by category."""
        result = await session.execute(
            select(MemoryProfileModel).where(
                MemoryProfileModel.user_id == user_id
            ).order_by(MemoryProfileModel.category, MemoryProfileModel.key)
        )
        rows = result.scalars().all()
        profile: Dict[str, Dict[str, str]] = {}
        for r in rows:
            cat = r.category or "general"
            if cat not in profile:
                profile[cat] = {}
            profile[cat][r.key] = r.value
        return profile

    async def upsert(
        self,
        user_id: int,
        key: str,
        value: str,
        session: AsyncSession,
        category: str = "context",
        confidence: float = 1.0,
        source: Optional[str] = None,
    ) -> None:
        """Insert or update a memory entry."""
        stmt = insert(MemoryProfileModel).values(
            user_id=user_id,
            key=key,
            value=value,
            category=category,
            confidence=confidence,
            source=source,
            last_updated=datetime.now(timezone.utc),
        ).on_conflict_do_update(
            index_elements=["user_id", "key"],
            set_={
                "value": value,
                "category": category,
                "confidence": confidence,
                "source": source,
                "last_updated": datetime.now(timezone.utc),
            }
        )
        await session.execute(stmt)
        await session.commit()
        logger.debug(f"Upserted memory: {key}={value[:50]} (user={user_id})")

    async def delete(
        self,
        user_id: int,
        key: str,
        session: AsyncSession,
    ) -> bool:
        """Delete a memory entry. Returns True if deleted."""
        result = await session.execute(
            delete(MemoryProfileModel).where(
                MemoryProfileModel.user_id == user_id,
                MemoryProfileModel.key == key,
            )
        )
        await session.commit()
        return result.rowcount > 0

    async def bulk_upsert(
        self,
        user_id: int,
        entries: List[Dict[str, Any]],
        session: AsyncSession,
    ) -> int:
        """Bulk upsert multiple entries. Returns count inserted/updated."""
        count = 0
        for entry in entries:
            await self.upsert(
                user_id=user_id,
                key=entry["key"],
                value=entry["value"],
                session=session,
                category=entry.get("category", "context"),
                confidence=entry.get("confidence", 1.0),
                source=entry.get("source"),
            )
            count += 1
        return count

    async def search(
        self,
        user_id: int,
        query: str,
        session: AsyncSession,
    ) -> List[Dict[str, str]]:
        """Search memory entries with ILIKE pattern across key+value."""
        pattern = f"%{query.lower()}%"
        result = await session.execute(
            select(MemoryProfileModel).where(
                MemoryProfileModel.user_id == user_id,
                (MemoryProfileModel.key.ilike(pattern) |
                 MemoryProfileModel.value.ilike(pattern))
            ).order_by(MemoryProfileModel.last_updated.desc())
        )
        rows = result.scalars().all()
        return [
            {
                "key": r.key,
                "value": r.value,
                "category": r.category or "general",
                "confidence": r.confidence,
            }
            for r in rows
        ]

    async def get_context_string(
        self,
        user_id: int,
        session: AsyncSession,
    ) -> str:
        """Return formatted context string for Claude prompts."""
        profile = await self.get_all(user_id, session)
        return self.format_for_prompt(profile)

    def format_for_prompt(self, profile: Dict[str, Dict[str, str]]) -> str:
        """Format profile as context string for Claude prompts."""
        if not profile:
            return "No profile data available."
        lines = []
        for category, entries in profile.items():
            lines.append(f"\n[{category.upper()}]")
            for key, value in entries.items():
                lines.append(f"  {key}: {value}")
        return "\n".join(lines)
