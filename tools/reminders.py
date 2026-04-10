from typing import Dict, Any, List
from datetime import datetime, timedelta
import dateparser

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_

from .base import BaseTool, ToolResult, UserContext
from .registry import register_tool
from db.models import Reminder, Task


@register_tool
class CreateReminderTool(BaseTool):
    """Tool to create a reminder."""
    
    @property
    def name(self) -> str:
        return "create_reminder"
    
    @property
    def description(self) -> str:
        return "Create a reminder with message and time"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "message": {"type": "string", "description": "Reminder message"},
            "remind_at": {"type": "string", "description": "When to remind (natural language or ISO format)"},
            "task_id": {"type": "string", "description": "Optional task ID to link", "required": False},
            "recurrence": {"type": "string", "description": "Recurrence pattern (none, daily, weekly, monthly)", "required": False}
        }
    
    @property
    def required_parameters(self) -> List[str]:
        return ["message", "remind_at"]
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        remind_at_str = parameters["remind_at"]
        
        # Parse reminder time with natural language support
        try:
            remind_at = datetime.fromisoformat(remind_at_str.replace('Z', '+00:00'))
        except ValueError:
            # Try natural language parsing with Belgrade timezone
            remind_at = dateparser.parse(
                remind_at_str,
                settings={
                    'TIMEZONE': 'Europe/Belgrade',
                    'RETURN_AS_TIMEZONE_AWARE': True,
                    'PREFER_DATES_FROM': 'future'
                }
            )
            if not remind_at:
                return ToolResult.error(f"Could not parse reminder time: {remind_at_str}")
        
        # Validate remind_at is in the future
        now = datetime.now(remind_at.tzinfo)
        if remind_at <= now:
            return ToolResult.error("Reminder time must be in the future")
        
        # Validate task_id if provided
        task_id = parameters.get("task_id")
        if task_id:
            query = select(Task).where(
                and_(Task.id == task_id, Task.user_id == context.user_id)
            )
            result = await db_session.execute(query)
            task = result.scalar_one_or_none()
            if not task:
                return ToolResult.error("Task not found")
        
        reminder = Reminder(
            user_id=context.user_id,
            task_id=task_id,
            message=parameters["message"],
            remind_at=remind_at,
            recurrence=parameters.get("recurrence", "none")
        )
        
        db_session.add(reminder)
        await db_session.commit()
        
        # Format friendly time display
        time_display = remind_at.strftime("%b %d at %H:%M")
        if remind_at.date() == datetime.now().date():
            time_display = remind_at.strftime("today at %H:%M")
        elif remind_at.date() == (datetime.now() + timedelta(days=1)).date():
            time_display = remind_at.strftime("tomorrow at %H:%M")
        
        return ToolResult.success(
            f"Reminder set: {parameters['message']} ({time_display})",
            data={
                "reminder_id": str(reminder.id),
                "message": reminder.message,
                "remind_at": reminder.remind_at.isoformat()
            }
        )


@register_tool
class ListRemindersTool(BaseTool):
    """Tool to list upcoming reminders."""
    
    @property
    def name(self) -> str:
        return "list_reminders"
    
    @property
    def description(self) -> str:
        return "List upcoming reminders"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "status": {"type": "string", "description": "Filter by status", "required": False},
            "days_ahead": {"type": "integer", "description": "Days to look ahead", "required": False},
            "limit": {"type": "integer", "description": "Maximum number of reminders", "required": False}
        }
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        query = select(Reminder).where(Reminder.user_id == context.user_id)
        
        if status := parameters.get("status"):
            query = query.where(Reminder.status == status)
        
        days_ahead = parameters.get("days_ahead", 7)
        end_date = datetime.utcnow() + timedelta(days=days_ahead)
        query = query.where(Reminder.remind_at <= end_date)
        
        query = query.order_by(Reminder.remind_at.asc())
        
        if limit := parameters.get("limit", 10):
            query = query.limit(limit)
        
        result = await db_session.execute(query)
        reminders = result.scalars().all()
        
        reminder_list = []
        for reminder in reminders:
            reminder_data = {
                "id": str(reminder.id),
                "message": reminder.message,
                "remind_at": reminder.remind_at.isoformat(),
                "status": reminder.status,
                "task_id": str(reminder.task_id) if reminder.task_id else None,
                "recurrence": reminder.recurrence
            }
            reminder_list.append(reminder_data)
        
        return ToolResult.success(
            f"Found {len(reminders)} reminders",
            data={"reminders": reminder_list, "count": len(reminders)}
        )


@register_tool
class SnoozeReminderTool(BaseTool):
    """Tool to snooze a reminder."""
    
    @property
    def name(self) -> str:
        return "snooze_reminder"
    
    @property
    def description(self) -> str:
        return "Snooze a reminder by specified minutes"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "reminder_id": {"type": "string", "description": "Reminder ID to snooze"},
            "minutes": {"type": "integer", "description": "Minutes to snooze", "required": False}
        }
    
    @property
    def required_parameters(self) -> List[str]:
        return ["reminder_id"]
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        reminder_id = parameters["reminder_id"]
        minutes = parameters.get("minutes", 15)
        
        query = select(Reminder).where(
            and_(Reminder.id == reminder_id, Reminder.user_id == context.user_id)
        )
        result = await db_session.execute(query)
        reminder = result.scalar_one_or_none()
        
        if not reminder:
            return ToolResult.error("Reminder not found")
        
        reminder.remind_at = reminder.remind_at + timedelta(minutes=minutes)
        reminder.status = "pending"
        
        await db_session.commit()
        
        return ToolResult.success(
            f"Snoozed reminder for {minutes} minutes",
            data={
                "reminder_id": str(reminder.id),
                "new_time": reminder.remind_at.isoformat()
            }
        )


@register_tool
class CompleteReminderTool(BaseTool):
    """Tool to mark a reminder as completed."""
    
    @property
    def name(self) -> str:
        return "complete_reminder"
    
    @property
    def description(self) -> str:
        return "Mark a reminder as completed"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "reminder_id": {"type": "string", "description": "Reminder ID to complete"}
        }
    
    @property
    def required_parameters(self) -> List[str]:
        return ["reminder_id"]
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        reminder_id = parameters["reminder_id"]
        
        query = select(Reminder).where(
            and_(Reminder.id == reminder_id, Reminder.user_id == context.user_id)
        )
        result = await db_session.execute(query)
        reminder = result.scalar_one_or_none()
        
        if not reminder:
            return ToolResult.error("Reminder not found")
        
        reminder.status = "completed"
        reminder.completed_at = datetime.utcnow()
        
        await db_session.commit()
        
        return ToolResult.success(
            f"Completed reminder: {reminder.message[:50]}...",
            data={
                "reminder_id": str(reminder.id),
                "message": reminder.message
            }
        )


@register_tool
class RescheduleReminderTool(BaseTool):
    """Tool to reschedule a reminder to a new time."""
    
    @property
    def name(self) -> str:
        return "reschedule_reminder"
    
    @property
    def description(self) -> str:
        return "Reschedule a reminder to a new time"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "reminder_id": {"type": "string", "description": "Reminder ID to reschedule"},
            "new_time": {"type": "string", "description": "New reminder time (natural language or ISO)"}
        }
    
    @property
    def required_parameters(self) -> List[str]:
        return ["reminder_id", "new_time"]
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        reminder_id = parameters["reminder_id"]
        new_time_str = parameters["new_time"]
        
        query = select(Reminder).where(
            and_(Reminder.id == reminder_id, Reminder.user_id == context.user_id)
        )
        result = await db_session.execute(query)
        reminder = result.scalar_one_or_none()
        
        if not reminder:
            return ToolResult.error("Reminder not found")
        
        # Parse new time
        try:
            new_time = datetime.fromisoformat(new_time_str.replace('Z', '+00:00'))
        except ValueError:
            new_time = dateparser.parse(
                new_time_str,
                settings={
                    'TIMEZONE': 'Europe/Belgrade',
                    'RETURN_AS_TIMEZONE_AWARE': True,
                    'PREFER_DATES_FROM': 'future'
                }
            )
            if not new_time:
                return ToolResult.error(f"Could not parse new time: {new_time_str}")
        
        # Validate new time is in the future
        now = datetime.now(new_time.tzinfo)
        if new_time <= now:
            return ToolResult.error("New reminder time must be in the future")
        
        reminder.remind_at = new_time
        reminder.status = "pending"
        
        await db_session.commit()
        
        time_display = new_time.strftime("%b %d at %H:%M")
        
        return ToolResult.success(
            f"Rescheduled reminder to {time_display}",
            data={
                "reminder_id": str(reminder.id),
                "new_time": new_time.isoformat()
            }
        )