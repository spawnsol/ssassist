"""
Seed initial memory profile for Miloš Milić.
Run once on first startup via: python -m memory.seed
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from db.session import async_session_factory
from memory.profile import MemoryProfile

AUTHORISED_USER_ID = int(os.getenv("AUTHORISED_USER_ID", "811647055"))

SEED_DATA = [
    # Professional
    {"key": "role", "value": "CEO", "category": "professional"},
    {"key": "companies", "value": "Spawn Solutions d.o.o., Spawn Solutions LLC, Wafian, Baristika", "category": "professional"},
    {"key": "active_clients", "value": "Herald AI (Swiss legal RAG), Coca-Cola HBC Serbia (HoReCa data), CheckIT Learning (EBRD)", "category": "professional"},
    {"key": "core_team", "value": "Dušan (CBDO), Dragan (data engineer), Miloš Trivković (data engineer), Momir (fullstack), Milica (ops)", "category": "professional"},
    {"key": "stack", "value": "Interactive Brokers API, Binance/Kraken, React Native, Node.js, PostgreSQL, Python", "category": "professional"},
    {"key": "active_legal", "value": "Leonid Blokhin dispute — lawyer engaged", "category": "professional"},
    # Personal
    {"key": "location", "value": "Novi Sad / Sremski Karlovci, Serbia. Retreat in Neštin.", "category": "personal"},
    {"key": "partner", "value": "Slavena", "category": "personal"},
    {"key": "children", "value": "Three children", "category": "personal"},
    {"key": "creative_outlet", "value": "Electronic music — DJ, producer, promoter (20+ years). Currently producing Drifttt (dub techno, 124 BPM, A Minor, Ableton Live 12)", "category": "personal"},
    # Goals
    {"key": "goal_family_home", "value": "Buy family home in Sremski Karlovci by 2027", "category": "goals"},
    # Preferences
    {"key": "communication_style", "value": "Direct, no fluff. Dislikes generic advice. Prefers honest over comfortable.", "category": "preference"},
    {"key": "timezone", "value": "Europe/Belgrade", "category": "preference"},
    {"key": "language", "value": "English preferred for work, Serbian for casual", "category": "preference"},
    {"key": "briefing_time", "value": "07:30 Europe/Belgrade", "category": "preference"},
]


async def seed():
    profile = MemoryProfile()
    async with async_session_factory() as session:
        count = await profile.bulk_upsert(AUTHORISED_USER_ID, SEED_DATA, session)
        print(f"✅ Seeded {count} memory entries for user {AUTHORISED_USER_ID}")


if __name__ == "__main__":
    asyncio.run(seed())
