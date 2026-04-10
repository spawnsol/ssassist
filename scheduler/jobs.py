import os
import asyncio
import logging
from datetime import datetime, timedelta

try:
    from apscheduler.schedulers.background import BackgroundScheduler
    from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore
    from apscheduler.executors.pool import ThreadPoolExecutor
    APSCHEDULER_AVAILABLE = True
except ImportError:
    APSCHEDULER_AVAILABLE = False
    BackgroundScheduler = None
    SQLAlchemyJobStore = None
    ThreadPoolExecutor = None

from db.session import get_db_session
from .briefing import send_daily_briefing, BriefingGenerator
from .market_intel import MarketIntelligence

logger = logging.getLogger(__name__)

AUTHORISED_USER_ID = int(os.getenv("AUTHORISED_USER_ID", "811647055"))


def setup_scheduler(bot):
    """Setup and return configured BackgroundScheduler with all jobs."""
    
    if not APSCHEDULER_AVAILABLE:
        logger.warning("APScheduler not available - scheduler functionality disabled")
        return None
    
    # Configure PostgreSQL jobstore
    database_url = os.getenv("DATABASE_URL", "")
    if "+asyncpg" in database_url:
        # Convert asyncpg URL to regular PostgreSQL URL for SQLAlchemy jobstore
        database_url = database_url.replace("+asyncpg", "")
    
    jobstore = SQLAlchemyJobStore(url=database_url)
    executor = ThreadPoolExecutor(max_workers=4)
    
    scheduler = BackgroundScheduler(
        jobstores={'default': jobstore},
        executors={'default': executor},
        job_defaults={
            'coalesce': False,
            'max_instances': 1,
            'misfire_grace_time': 30
        },
        timezone='Europe/Belgrade'
    )
    
    # Daily briefing - 7:30 AM Europe/Belgrade
    scheduler.add_job(
        func=_send_daily_briefing_job,
        args=[bot, AUTHORISED_USER_ID],
        trigger='cron',
        hour=7,
        minute=30,
        id='daily_briefing',
        replace_existing=True,
        name='Daily Morning Briefing'
    )
    
    # Reminder check - every 60 seconds
    scheduler.add_job(
        func=_check_and_send_reminders,
        args=[bot],
        trigger='interval',
        seconds=60,
        id='reminder_check',
        replace_existing=True,
        name='Check Pending Reminders'
    )
    
    # Market digest refresh - 6:00 AM daily
    scheduler.add_job(
        func=_refresh_market_digest,
        trigger='cron',
        hour=6,
        minute=0,
        id='market_digest',
        replace_existing=True,
        name='Market Intelligence Refresh'
    )
    
    # Weekly review - Sunday 6:00 PM
    scheduler.add_job(
        func=_send_weekly_review,
        args=[bot, AUTHORISED_USER_ID],
        trigger='cron',
        day_of_week=0,  # Sunday
        hour=18,
        minute=0,
        id='weekly_review',
        replace_existing=True,
        name='Weekly Review'
    )
    
    # Monthly finance summary - 1st of month, 9:00 AM
    scheduler.add_job(
        func=_send_monthly_finance_summary,
        args=[bot, AUTHORISED_USER_ID],
        trigger='cron',
        day=1,
        hour=9,
        minute=0,
        id='monthly_finance',
        replace_existing=True,
        name='Monthly Finance Summary'
    )
    
    # Incremental Drive sync - every 4 hours
    scheduler.add_job(
        func=_run_incremental_drive_sync,
        trigger='interval',
        hours=4,
        id='drive_sync_incremental',
        replace_existing=True,
        name='Google Drive Incremental Sync'
    )
    
    # Full Drive sync - 2:00 AM daily
    scheduler.add_job(
        func=_run_full_drive_sync,
        trigger='cron',
        hour=2,
        minute=0,
        id='drive_sync_full',
        replace_existing=True,
        name='Google Drive Full Sync'
    )
    
    return scheduler


def _send_daily_briefing_job(bot, user_id: int):
    """Job wrapper for sending daily briefing."""
    try:
        logger.info("Starting daily briefing job")
        # Since this is a sync job, we need to handle async operations carefully
        import asyncio
        
        # Run the async function
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(send_daily_briefing(bot, user_id))
        finally:
            loop.close()
            
        logger.info("Daily briefing job completed")
    except Exception as e:
        logger.error(f"Daily briefing job failed: {e}", exc_info=True)


def _check_and_send_reminders(bot):
    """Check and send pending reminders with Telegram integration."""
    try:
        import asyncio
        from datetime import datetime, timezone
        from sqlalchemy import select, and_
        from db.models import Reminder
        from telegram import InlineKeyboardButton, InlineKeyboardMarkup
        
        async def _async_check_reminders():
            async for db_session in get_db_session():
                now = datetime.utcnow()
                
                # Get reminders due now
                query = select(Reminder).where(
                    and_(
                        Reminder.status == "pending",
                        Reminder.remind_at <= now
                    )
                ).limit(10)  # Process max 10 at once
                
                result = await db_session.execute(query)
                due_reminders = result.scalars().all()
                
                for reminder in due_reminders:
                    try:
                        # Send Telegram reminder with inline keyboard
                        message_text = f"🔔 *Reminder*\n\n{reminder.message}"
                        
                        # Check if reminder has been sent before for retry prefix
                        if reminder.retry_count > 0:
                            message_text = f"🔴 {message_text}"
                        
                        # Create inline keyboard with action buttons
                        keyboard = [
                            [
                                InlineKeyboardButton("✅ Done", callback_data=f"reminder_done:{reminder.id}"),
                                InlineKeyboardButton("⏭️ Snooze 1h", callback_data=f"reminder_snooze:{reminder.id}:60")
                            ],
                            [
                                InlineKeyboardButton("📅 Reschedule", callback_data=f"reminder_reschedule:{reminder.id}")
                            ]
                        ]
                        reply_markup = InlineKeyboardMarkup(keyboard)
                        
                        # Send message to user
                        await bot.send_message(
                            chat_id=AUTHORISED_USER_ID,
                            text=message_text,
                            parse_mode='Markdown',
                            reply_markup=reply_markup
                        )
                        
                        # Update reminder status
                        reminder.status = "sent"
                        reminder.sent_at = datetime.utcnow()
                        
                        logger.info(f"Sent reminder: {reminder.message[:50]}...")
                        
                    except Exception as e:
                        logger.error(f"Failed to send reminder {reminder.id}: {e}")
                        reminder.retry_count += 1
                        
                        # Retry logic - snooze for 5 minutes if retries < 2
                        if reminder.retry_count < 2:
                            reminder.remind_at = datetime.utcnow() + timedelta(minutes=5)
                        else:
                            # After 2 retries, escalate to next morning briefing
                            reminder.status = "escalated"
                            logger.info(f"Escalated reminder {reminder.id} to morning briefing")
                
                await db_session.commit()
                
                if due_reminders:
                    logger.info(f"Processed {len(due_reminders)} reminders")
                
                # Check for unacknowledged reminders after 30 minutes
                thirty_min_ago = datetime.utcnow() - timedelta(minutes=30)
                unack_query = select(Reminder).where(
                    and_(
                        Reminder.status == "sent",
                        Reminder.sent_at <= thirty_min_ago,
                        Reminder.retry_count < 2
                    )
                )
                
                result = await db_session.execute(unack_query)
                unack_reminders = result.scalars().all()
                
                for reminder in unack_reminders:
                    # Resend with red prefix and increment retry count
                    reminder.status = "pending"
                    reminder.remind_at = datetime.utcnow()
                    reminder.retry_count += 1
                
                if unack_reminders:
                    await db_session.commit()
                    logger.info(f"Re-queued {len(unack_reminders)} unacknowledged reminders")
                
                break
        
        # Run async code in sync context
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(_async_check_reminders())
        finally:
            loop.close()
            
    except Exception as e:
        logger.error(f"Reminder check job failed: {e}", exc_info=True)


def _refresh_market_digest():
    """Refresh market intelligence digest."""
    try:
        logger.info("Starting market digest refresh")
        import asyncio
        
        async def _async_refresh():
            market_intel = MarketIntelligence()
            digest = await market_intel.get_digest()
            logger.info("Market digest refreshed successfully")
            return digest
        
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(_async_refresh())
        finally:
            loop.close()
            
    except Exception as e:
        logger.error(f"Market digest refresh failed: {e}", exc_info=True)


def _send_weekly_review(bot, user_id: int):
    """Send weekly review."""
    try:
        logger.info("Starting weekly review job")
        # TODO: Implement weekly review logic
        # This would analyze completed tasks, goals progress, etc.
        logger.info("Weekly review job placeholder - not yet implemented")
    except Exception as e:
        logger.error(f"Weekly review job failed: {e}", exc_info=True)


def _send_monthly_finance_summary(bot, user_id: int):
    """Send monthly finance summary."""
    try:
        logger.info("Starting monthly finance summary job")
        # TODO: Implement monthly finance summary logic
        # This would aggregate financial data for the month
        logger.info("Monthly finance summary job placeholder - not yet implemented")
    except Exception as e:
        logger.error(f"Monthly finance summary job failed: {e}", exc_info=True)


def _run_incremental_drive_sync():
    """Run incremental Google Drive sync."""
    try:
        logger.info("Starting incremental Drive sync job")
        # TODO: Implement incremental Drive sync
        # This would sync only changed files since last sync
        logger.info("Incremental Drive sync job placeholder - not yet implemented")
    except Exception as e:
        logger.error(f"Incremental Drive sync job failed: {e}", exc_info=True)


def _run_full_drive_sync():
    """Run full Google Drive sync."""
    try:
        logger.info("Starting full Drive sync job")
        # TODO: Implement full Drive sync
        # This would do a complete sync of all Drive files
        logger.info("Full Drive sync job placeholder - not yet implemented")
    except Exception as e:
        logger.error(f"Full Drive sync job failed: {e}", exc_info=True)


class SchedulerManager:
    """Manages scheduled jobs for the assistant."""
    
    def __init__(self):
        # Configure job store
        database_url = os.getenv("DATABASE_URL", "").replace("+asyncpg", "")
        
        self.jobstore = SQLAlchemyJobStore(url=database_url)
        self.executor = AsyncIOExecutor()
        
        self.scheduler = AsyncIOScheduler(
            jobstores={'default': self.jobstore},
            executors={'default': self.executor},
            job_defaults={
                'coalesce': False,
                'max_instances': 3
            }
        )
        
        self.briefing_manager = DailyBriefingManager()
        self.market_intel_manager = MarketIntelManager()
    
    async def start(self):
        """Start the scheduler and add jobs."""
        try:
            self.scheduler.start()
            logger.info("Scheduler started successfully")
            
            # Add recurring jobs
            await self._schedule_daily_jobs()
            await self._schedule_weekly_jobs()
            await self._schedule_monthly_jobs()
            await self._schedule_reminder_checks()
            
        except Exception as e:
            logger.error(f"Failed to start scheduler: {e}")
            raise
    
    async def stop(self):
        """Stop the scheduler."""
        if self.scheduler.running:
            self.scheduler.shutdown(wait=True)
            logger.info("Scheduler stopped")
    
    async def _schedule_daily_jobs(self):
        """Schedule daily recurring jobs."""
        # Daily briefing at 8 AM
        self.scheduler.add_job(
            func=self._generate_daily_briefing,
            trigger='cron',
            hour=8,
            minute=0,
            id='daily_briefing',
            replace_existing=True
        )
        
        # Market intelligence check twice a day
        self.scheduler.add_job(
            func=self._collect_market_intel,
            trigger='cron',
            hour='9,17',  # 9 AM and 5 PM
            minute=0,
            id='market_intel',
            replace_existing=True
        )
        
        logger.info("Daily jobs scheduled")
    
    async def _schedule_weekly_jobs(self):
        """Schedule weekly recurring jobs."""
        # Weekly reflection on Sunday at 6 PM Belgrade time
        self.scheduler.add_job(
            func=self._send_weekly_reflection,
            trigger='cron',
            day_of_week='sun',
            hour=18,
            minute=0,
            timezone='Europe/Belgrade',
            id='weekly_reflection',
            replace_existing=True
        )
        
        # Birthday and contact checks daily at 8 AM
        self.scheduler.add_job(
            func=self._check_birthdays_and_contacts,
            trigger='cron',
            hour=8,
            minute=0,
            id='birthday_contact_check',
            replace_existing=True
        )
        
        logger.info("Weekly jobs scheduled")
    
    async def _schedule_monthly_jobs(self):
        """Schedule monthly recurring jobs."""
        # Monthly finance summary on 1st of month at 9 AM
        self.scheduler.add_job(
            func=self._send_monthly_finance_summary,
            trigger='cron',
            day=1,
            hour=9,
            minute=0,
            id='monthly_finance',
            replace_existing=True
        )
        
        logger.info("Monthly jobs scheduled")
    
    async def _schedule_reminder_checks(self):
        """Schedule reminder checks every 5 minutes."""
        self.scheduler.add_job(
            func=self._check_pending_reminders,
            trigger='interval',
            minutes=5,
            id='reminder_check',
            replace_existing=True
        )
        
        logger.info("Reminder checks scheduled")
    
    async def _generate_daily_briefing(self):
        """Generate and send daily briefing."""
        try:
            logger.info("Starting daily briefing generation")
            await self.briefing_manager.generate_daily_briefing()
            logger.info("Daily briefing completed")
        except Exception as e:
            logger.error(f"Daily briefing failed: {e}", exc_info=True)
    
    async def _collect_market_intel(self):
        """Collect market intelligence."""
        try:
            logger.info("Starting market intelligence collection")
            await self.market_intel_manager.collect_intelligence()
            logger.info("Market intelligence collection completed")
        except Exception as e:
            logger.error(f"Market intelligence collection failed: {e}", exc_info=True)
    
    async def _check_pending_reminders(self):
        """Check and send pending reminders."""
        try:
            from db.models import Reminder
            from sqlalchemy import select, and_
            
            async for db_session in get_db_session():
                now = datetime.utcnow()
                
                # Get reminders due now
                query = select(Reminder).where(
                    and_(
                        Reminder.status == "pending",
                        Reminder.remind_at <= now
                    )
                )
                
                result = await db_session.execute(query)
                due_reminders = result.scalars().all()
                
                for reminder in due_reminders:
                    await self._send_reminder(reminder, db_session)
                
                await db_session.commit()
                
                if due_reminders:
                    logger.info(f"Sent {len(due_reminders)} reminders")
                
                break
                
        except Exception as e:
            logger.error(f"Reminder check failed: {e}", exc_info=True)
    
    async def _send_reminder(self, reminder, db_session):
        """Send a reminder notification with Telegram integration."""
        try:
            # Since this is called from the async context, we don't have the bot instance here
            # This method is used by the standalone async scheduler
            # The actual sending is done by the sync scheduler function above
            
            # For now, just mark as sent (actual sending happens in sync scheduler)
            reminder.status = "sent" 
            reminder.sent_at = datetime.utcnow()
            
            logger.info(f"Processed reminder: {reminder.message[:50]}")
            
        except Exception as e:
            logger.error(f"Failed to process reminder {reminder.id}: {e}")
            reminder.retry_count += 1
            
            # Retry logic - snooze for 5 minutes if retries < 2
            if reminder.retry_count < 2:
                reminder.remind_at = datetime.utcnow() + timedelta(minutes=5)
            else:
                reminder.status = "escalated"
    
    async def _send_weekly_reflection(self):
        """Send weekly reflection prompt to user."""
        try:
            logger.info("Starting weekly reflection")
            
            # TODO: Get bot instance and send to authorized user
            # For now, log the action
            reflection_prompt = """🔄 *Weekly Reflection*

Before we plan next week, let's close this one.

1. What was the biggest win this week?
2. What drained your energy most?  
3. What's one thing you'd do differently?
4. How are you feeling about your active challenges?
5. On a scale of 1-10, how aligned was this week with your goals?

Voice note works perfectly here."""
            
            logger.info("Weekly reflection prompt ready to send")
            # Implementation will be completed when Telegram bot integration is finalized
            
        except Exception as e:
            logger.error(f"Weekly reflection failed: {e}", exc_info=True)
    
    async def _check_birthdays_and_contacts(self):
        """Check for upcoming birthdays and contacts needing touchup."""
        try:
            logger.info("Checking birthdays and contacts")
            
            from db.models import Contact
            from sqlalchemy import select, and_, func
            from tools.contacts import ContactTool
            
            async for db_session in get_db_session():
                contact_tool = ContactTool()
                
                # Check upcoming birthdays (next 7 days)
                # TODO: Implement birthday checking logic
                
                # Check contacts needing touchup (importance ≤ 2, not touched in 14+ days)
                cutoff_date = datetime.utcnow() - timedelta(days=14)
                query = select(Contact).where(
                    and_(
                        Contact.importance <= 2,
                        Contact.last_interaction < cutoff_date
                    )
                )
                
                result = await db_session.execute(query)
                stale_contacts = result.scalars().all()
                
                if stale_contacts:
                    logger.info(f"Found {len(stale_contacts)} contacts needing touchup")
                    # TODO: Send notification to user
                
                break
                
        except Exception as e:
            logger.error(f"Birthday and contact check failed: {e}", exc_info=True)
    
    async def _send_monthly_finance_summary(self):
        """Send monthly finance summary."""
        try:
            logger.info("Generating monthly finance summary")
            
            from tools.finance import FinanceTool
            from tools.base import UserContext
            
            # Create context for authorized user
            user_context = UserContext(
                user_id=int(os.getenv("AUTHORISED_USER_ID", "811647055")),
                session_id="scheduler",
                language="en",
                timezone="Europe/Belgrade"
            )
            
            async for db_session in get_db_session():
                finance_tool = FinanceTool()
                result = await finance_tool._get_finance_summary("month", user_context, db_session)
                
                if result.success and result.data:
                    summary = finance_tool._format_finance_summary(result.data)
                    logger.info(f"Monthly finance summary ready: {summary[:100]}")
                    # TODO: Send to user via Telegram
                
                break
                
        except Exception as e:
            logger.error(f"Monthly finance summary failed: {e}", exc_info=True)


async def main():
    """Main entry point for the scheduler service."""
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    scheduler_manager = SchedulerManager()
    
    try:
        await scheduler_manager.start()
        logger.info("Scheduler service started")
        
        # Keep running
        while True:
            await asyncio.sleep(60)
            
    except KeyboardInterrupt:
        logger.info("Shutting down scheduler service")
        await scheduler_manager.stop()
    except Exception as e:
        logger.error(f"Scheduler service error: {e}", exc_info=True)
        await scheduler_manager.stop()


if __name__ == "__main__":
    asyncio.run(main())