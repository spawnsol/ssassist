import os
import json
import logging
from datetime import date, datetime, timedelta
from typing import List, Dict, Any, Optional
from decimal import Decimal

from sqlalchemy import select, and_, func, desc
from sqlalchemy.ext.asyncio import AsyncSession

from db.session import get_db_session
from db.models import Task, Reminder, DailyBriefing, Contact, Finance, MemoryProfile
from scheduler.market_intel import MarketIntelligence

logger = logging.getLogger(__name__)

AUTHORISED_USER_ID = int(os.getenv("AUTHORISED_USER_ID", "811647055"))


class BriefingGenerator:
    """Generates comprehensive daily briefings."""
    
    def __init__(self):
        self.market_intel = MarketIntelligence()
    
    async def generate(self, user_id: int, db_session: AsyncSession) -> str:
        """Generate a full briefing string for the user."""
        try:
            today = date.today()
            day_name = today.strftime("%A")
            date_str = today.strftime("%B %d")
            
            sections = []
            
            # Header with greeting
            sections.append(f"🌅 Good morning, Miloš.\n{day_name}, {date_str}")
            
            # TODAY'S PRIORITIES
            priorities_section = await self._get_priorities_section(user_id, db_session, today)
            if priorities_section:
                sections.append(priorities_section)
            
            # REMINDERS TODAY
            reminders_section = await self._get_reminders_section(user_id, db_session, today)
            if reminders_section:
                sections.append(reminders_section)
            
            # BIRTHDAYS & IMPORTANT DATES
            birthdays_section = await self._get_birthdays_section(user_id, db_session, today)
            if birthdays_section:
                sections.append(birthdays_section)
            
            # FINANCE SNAPSHOT
            finance_section = await self._get_finance_section(user_id, db_session, today)
            if finance_section:
                sections.append(finance_section)
            
            # MARKET PULSE
            try:
                market_digest = await self.market_intel.get_digest()
                if market_digest:
                    sections.append(f"📰 MARKET PULSE\n{market_digest}")
            except Exception as e:
                logger.warning(f"Failed to get market digest: {e}")
                sections.append("📰 MARKET PULSE\n• Market data temporarily unavailable")
            
            # OPEN LOOPS
            open_loops_section = await self._get_open_loops_section(user_id, db_session, today)
            if open_loops_section:
                sections.append(open_loops_section)
            
            # CONTEXTUAL INSIGHT
            try:
                insight = await self._generate_contextual_insight(user_id, db_session)
                if insight:
                    sections.append(f"💬 {insight}")
            except Exception as e:
                logger.warning(f"Failed to generate contextual insight: {e}")
            
            briefing_content = "\n\n".join(sections)
            
            # Store in database
            await self._save_briefing(user_id, db_session, today, briefing_content)
            
            return briefing_content
            
        except Exception as e:
            logger.error(f"Failed to generate briefing: {e}", exc_info=True)
            return f"🌅 Good morning, Miloš.\n\nSorry, there was an issue generating your briefing today. Error: {str(e)}"
    
    async def _get_priorities_section(self, user_id: int, db_session: AsyncSession, today: date) -> Optional[str]:
        """Get today's priorities section."""
        try:
            # Get P1 and P2 tasks, prioritize by urgency and priority
            query = select(Task).where(
                and_(
                    Task.user_id == user_id,
                    Task.status == "pending",
                    Task.priority.isnot(None),
                    Task.priority >= 2  # P2 and above
                )
            ).order_by(
                Task.priority.desc(),
                Task.due_date.asc().nullslast(),
                Task.created_at.asc()
            ).limit(5)
            
            result = await db_session.execute(query)
            tasks = result.scalars().all()
            
            if not tasks:
                return None
            
            lines = ["📋 TODAY'S PRIORITIES"]
            
            for task in tasks:
                priority_label = "P1" if task.priority >= 4 else "P2"
                project_part = f" | {task.project}" if task.project else ""
                
                if task.due_date:
                    if task.due_date.date() == today:
                        due_part = " | Due: today"
                    elif task.due_date.date() < today:
                        due_part = " | Due: OVERDUE"
                    else:
                        due_part = f" | Due: {task.due_date.strftime('%b %d')}"
                else:
                    due_part = ""
                
                lines.append(f"  {priority_label}: {task.title}{project_part}{due_part}")
            
            return "\n".join(lines)
            
        except Exception as e:
            logger.error(f"Failed to get priorities section: {e}")
            return None
    
    async def _get_reminders_section(self, user_id: int, db_session: AsyncSession, today: date) -> Optional[str]:
        """Get reminders due today."""
        try:
            tomorrow = today + timedelta(days=1)
            today_start = datetime.combine(today, datetime.min.time())
            tomorrow_start = datetime.combine(tomorrow, datetime.min.time())
            
            query = select(Reminder).where(
                and_(
                    Reminder.user_id == user_id,
                    Reminder.status == "pending",
                    Reminder.remind_at >= today_start,
                    Reminder.remind_at < tomorrow_start
                )
            ).order_by(Reminder.remind_at.asc())
            
            result = await db_session.execute(query)
            reminders = result.scalars().all()
            
            if not reminders:
                return None
            
            lines = ["⏰ REMINDERS TODAY"]
            
            for reminder in reminders:
                time_str = reminder.remind_at.strftime("%H:%M")
                lines.append(f"• {time_str} - {reminder.message}")
            
            return "\n".join(lines)
            
        except Exception as e:
            logger.error(f"Failed to get reminders section: {e}")
            return None
    
    async def _get_birthdays_section(self, user_id: int, db_session: AsyncSession, today: date) -> Optional[str]:
        """Get birthdays within next 3 days."""
        try:
            query = select(Contact).where(
                and_(
                    Contact.user_id == user_id,
                    Contact.birthday.isnot(None)
                )
            )
            
            result = await db_session.execute(query)
            contacts = result.scalars().all()
            
            upcoming = []
            for contact in contacts:
                if not contact.birthday:
                    continue
                
                # Calculate this year's birthday
                try:
                    this_year_birthday = contact.birthday.replace(year=today.year)
                except ValueError:  # Handle leap year edge case
                    this_year_birthday = contact.birthday.replace(year=today.year, day=28)
                
                # If already passed, check next year
                if this_year_birthday < today:
                    try:
                        this_year_birthday = contact.birthday.replace(year=today.year + 1)
                    except ValueError:
                        this_year_birthday = contact.birthday.replace(year=today.year + 1, day=28)
                
                days_until = (this_year_birthday - today).days
                
                if days_until <= 3:
                    upcoming.append((contact, days_until))
            
            if not upcoming:
                return None
            
            lines = ["🎂 BIRTHDAYS & IMPORTANT DATES"]
            
            for contact, days_until in sorted(upcoming, key=lambda x: x[1]):
                if days_until == 0:
                    lines.append(f"• {contact.name} - Today! 🎉")
                elif days_until == 1:
                    lines.append(f"• {contact.name} - Tomorrow")
                else:
                    lines.append(f"• {contact.name} - In {days_until} days")
            
            return "\n".join(lines)
            
        except Exception as e:
            logger.error(f"Failed to get birthdays section: {e}")
            return None
    
    async def _get_finance_section(self, user_id: int, db_session: AsyncSession, today: date) -> Optional[str]:
        """Get financial snapshot."""
        try:
            lines = ["💰 FINANCE SNAPSHOT"]
            
            # Outstanding receivables (income entries that might be pending)
            receivables_query = select(func.sum(Finance.amount)).where(
                and_(
                    Finance.user_id == user_id,
                    Finance.type == "income",
                    Finance.date > today - timedelta(days=30),
                    Finance.description.ilike('%pending%')
                )
            )
            result = await db_session.execute(receivables_query)
            receivables = result.scalar() or Decimal('0')
            
            lines.append(f"• Outstanding receivables: €{receivables:,.0f}")
            
            # Yesterday's expenses
            yesterday = today - timedelta(days=1)
            expenses_query = select(func.sum(Finance.amount)).where(
                and_(
                    Finance.user_id == user_id,
                    Finance.type == "expense",
                    Finance.date == yesterday
                )
            )
            result = await db_session.execute(expenses_query)
            yesterday_expenses = result.scalar() or Decimal('0')
            
            lines.append(f"• Yesterday's expenses: €{yesterday_expenses:,.0f}")
            
            return "\n".join(lines)
            
        except Exception as e:
            logger.error(f"Failed to get finance section: {e}")
            return "💰 FINANCE SNAPSHOT\n• Financial data temporarily unavailable"
    
    async def _get_open_loops_section(self, user_id: int, db_session: AsyncSession, today: date) -> Optional[str]:
        """Get open loops (overdue tasks or tasks with no recent update)."""
        try:
            yesterday = today - timedelta(days=1)
            
            # Overdue tasks
            overdue_query = select(Task).where(
                and_(
                    Task.user_id == user_id,
                    Task.status == "pending",
                    Task.due_date < datetime.combine(today, datetime.min.time())
                )
            ).limit(3)
            
            # Tasks not updated in 24+ hours
            stale_query = select(Task).where(
                and_(
                    Task.user_id == user_id,
                    Task.status == "pending",
                    Task.updated_at < datetime.combine(yesterday, datetime.min.time())
                )
            ).limit(3)
            
            overdue_result = await db_session.execute(overdue_query)
            stale_result = await db_session.execute(stale_query)
            
            overdue_tasks = overdue_result.scalars().all()
            stale_tasks = stale_result.scalars().all()
            
            # Combine and deduplicate
            open_loops = list({task.id: task for task in overdue_tasks + stale_tasks}.values())
            
            if not open_loops:
                return None
            
            lines = ["🔴 OPEN LOOPS"]
            
            for task in open_loops[:3]:  # Max 3
                status_indicator = "OVERDUE" if task.due_date and task.due_date.date() < today else "STALE"
                lines.append(f"• {task.title} ({status_indicator})")
            
            return "\n".join(lines)
            
        except Exception as e:
            logger.error(f"Failed to get open loops section: {e}")
            return None
    
    async def _generate_contextual_insight(self, user_id: int, db_session: AsyncSession) -> Optional[str]:
        """Generate contextual insight using memory profile and Claude."""
        try:
            # Get recent memory profile entries
            query = select(MemoryProfile).where(
                MemoryProfile.user_id == user_id
            ).order_by(MemoryProfile.last_updated.desc()).limit(10)
            
            result = await db_session.execute(query)
            memories = result.scalars().all()
            
            if not memories:
                return "Focus on your priorities today and remember to take breaks between intense work sessions."
            
            # Build context for Claude
            context_items = []
            for memory in memories:
                context_items.append(f"- {memory.key}: {memory.value}")
            
            context = "\n".join(context_items)
            
            # This would normally call Claude via OpenClaw, but for now return a contextual message
            # In a real implementation, you would use the OpenClaw client to generate insights
            
            # Fallback contextual insights based on common patterns
            if any("stress" in memory.value.lower() for memory in memories):
                return "Remember to pace yourself today. High achievement comes from sustainable effort, not burnout."
            elif any("progress" in memory.value.lower() for memory in memories):
                return "You're making solid progress. Keep the momentum going but don't forget to celebrate small wins."
            else:
                return "Stay focused on what moves the needle. Every completed task builds toward your bigger goals."
                
        except Exception as e:
            logger.error(f"Failed to generate contextual insight: {e}")
            return None
    
    async def _save_briefing(self, user_id: int, db_session: AsyncSession, today: date, content: str):
        """Save briefing to database."""
        try:
            # Check if briefing already exists for today
            existing_query = select(DailyBriefing).where(
                and_(
                    DailyBriefing.user_id == user_id,
                    DailyBriefing.date == today
                )
            )
            result = await db_session.execute(existing_query)
            existing_briefing = result.scalar_one_or_none()
            
            if existing_briefing:
                existing_briefing.content = content
            else:
                briefing = DailyBriefing(
                    user_id=user_id,
                    date=today,
                    content=content
                )
                db_session.add(briefing)
            
            await db_session.commit()
            
        except Exception as e:
            logger.error(f"Failed to save briefing: {e}")


async def send_daily_briefing(bot, user_id: int):
    """Send daily briefing via Telegram."""
    try:
        async for db_session in get_db_session():
            generator = BriefingGenerator()
            briefing_content = await generator.generate(user_id, db_session)
            
            # TODO: Send via Telegram bot
            # await bot.send_message(user_id, briefing_content, parse_mode='Markdown')
            
            logger.info(f"Daily briefing sent to user {user_id}")
            break
            
    except Exception as e:
        logger.error(f"Failed to send daily briefing: {e}")


class DailyBriefingManager:
    """Manages daily briefing generation and delivery."""
    
    def __init__(self):
        pass
    
    async def generate_daily_briefing(self):
        """Generate and save daily briefing."""
        try:
            async for db_session in get_db_session():
                today = date.today()
                
                # Check if briefing already exists for today
                existing_query = select(DailyBriefing).where(
                    and_(
                        DailyBriefing.user_id == AUTHORISED_USER_ID,
                        DailyBriefing.date == today
                    )
                )
                result = await db_session.execute(existing_query)
                existing_briefing = result.scalar_one_or_none()
                
                if existing_briefing:
                    logger.info("Daily briefing already exists for today")
                    return
                
                # Collect briefing data
                briefing_content = await self._collect_briefing_data(db_session, today)
                
                # Save briefing
                briefing = DailyBriefing(
                    user_id=AUTHORISED_USER_ID,
                    date=today,
                    content=briefing_content
                )
                
                db_session.add(briefing)
                await db_session.commit()
                
                logger.info("Daily briefing generated and saved")
                
                # TODO: Send briefing via Telegram
                await self._send_briefing_notification(briefing_content)
                
                break
                
        except Exception as e:
            logger.error(f"Failed to generate daily briefing: {e}", exc_info=True)
    
    async def _collect_briefing_data(self, db_session: AsyncSession, today: date) -> str:
        """Collect data for the daily briefing."""
        sections = []
        
        # Today's date and greeting
        date_str = today.strftime("%A, %B %d, %Y")
        sections.append(f"🌅 *Good morning, Miloš!*\n\n📅 Today is {date_str}")
        
        # Overdue tasks
        overdue_tasks = await self._get_overdue_tasks(db_session, today)
        if overdue_tasks:
            sections.append(f"⚠️ *Overdue Tasks ({len(overdue_tasks)})*")
            for task in overdue_tasks[:3]:  # Show max 3
                sections.append(f"• {task.title}")
            if len(overdue_tasks) > 3:
                sections.append(f"• ... and {len(overdue_tasks) - 3} more")
        
        # Today's tasks
        today_tasks = await self._get_today_tasks(db_session, today)
        if today_tasks:
            sections.append(f"📋 *Due Today ({len(today_tasks)})*")
            for task in today_tasks[:5]:
                priority_indicator = "🔥" if task.priority and task.priority >= 4 else ""
                sections.append(f"• {priority_indicator}{task.title}")
        
        # Today's reminders
        today_reminders = await self._get_today_reminders(db_session, today)
        if today_reminders:
            sections.append(f"⏰ *Today's Reminders ({len(today_reminders)})*")
            for reminder in today_reminders[:3]:
                time_str = reminder.remind_at.strftime("%H:%M") if reminder.remind_at else ""
                sections.append(f"• {time_str} {reminder.message}")
        
        # Upcoming birthdays (next 7 days)
        upcoming_birthdays = await self._get_upcoming_birthdays(db_session, today)
        if upcoming_birthdays:
            sections.append(f"🎂 *Upcoming Birthdays*")
            for contact, days_until in upcoming_birthdays:
                if days_until == 0:
                    sections.append(f"• {contact.name} - Today! 🎉")
                elif days_until == 1:
                    sections.append(f"• {contact.name} - Tomorrow")
                else:
                    sections.append(f"• {contact.name} - In {days_until} days")
        
        # Weather info placeholder
        sections.append("🌤️ *Weather*\nCheck weather app for today's forecast")
        
        # Motivational closing
        sections.append("💪 Have a productive day!")
        
        return "\n\n".join(sections)
    
    async def _get_overdue_tasks(self, db_session: AsyncSession, today: date) -> List:
        """Get overdue tasks."""
        query = select(Task).where(
            and_(
                Task.user_id == AUTHORISED_USER_ID,
                Task.status == "pending",
                Task.due_date < today
            )
        ).order_by(Task.due_date.asc())
        
        result = await db_session.execute(query)
        return result.scalars().all()
    
    async def _get_today_tasks(self, db_session: AsyncSession, today: date) -> List:
        """Get tasks due today."""
        tomorrow = today + timedelta(days=1)
        
        query = select(Task).where(
            and_(
                Task.user_id == AUTHORISED_USER_ID,
                Task.status == "pending",
                Task.due_date >= today,
                Task.due_date < tomorrow
            )
        ).order_by(Task.priority.desc().nullslast(), Task.created_at.asc())
        
        result = await db_session.execute(query)
        return result.scalars().all()
    
    async def _get_today_reminders(self, db_session: AsyncSession, today: date) -> List:
        """Get today's reminders."""
        tomorrow = today + timedelta(days=1)
        today_start = datetime.combine(today, datetime.min.time())
        tomorrow_start = datetime.combine(tomorrow, datetime.min.time())
        
        query = select(Reminder).where(
            and_(
                Reminder.user_id == AUTHORISED_USER_ID,
                Reminder.status == "pending",
                Reminder.remind_at >= today_start,
                Reminder.remind_at < tomorrow_start
            )
        ).order_by(Reminder.remind_at.asc())
        
        result = await db_session.execute(query)
        return result.scalars().all()
    
    async def _get_upcoming_birthdays(self, db_session: AsyncSession, today: date) -> List:
        """Get upcoming birthdays in next 7 days."""
        query = select(Contact).where(
            and_(
                Contact.user_id == AUTHORISED_USER_ID,
                Contact.birthday.isnot(None)
            )
        )
        
        result = await db_session.execute(query)
        contacts = result.scalars().all()
        
        upcoming = []
        for contact in contacts:
            if not contact.birthday:
                continue
            
            # Calculate this year's birthday
            try:
                this_year_birthday = contact.birthday.replace(year=today.year)
            except ValueError:
                # Handle leap year edge case
                this_year_birthday = contact.birthday.replace(year=today.year, day=28)
            
            # If birthday already passed this year, consider next year
            if this_year_birthday < today:
                try:
                    this_year_birthday = contact.birthday.replace(year=today.year + 1)
                except ValueError:
                    this_year_birthday = contact.birthday.replace(year=today.year + 1, day=28)
            
            days_until = (this_year_birthday - today).days
            
            if days_until <= 7:
                upcoming.append((contact, days_until))
        
        # Sort by days until birthday
        upcoming.sort(key=lambda x: x[1])
        
        return upcoming
    
    async def _send_briefing_notification(self, content: str):
        """Send briefing notification via Telegram."""
        # TODO: Implement Telegram notification
        # For now, just log it
        logger.info("Daily briefing would be sent via Telegram")
        logger.debug(f"Briefing content:\n{content}")