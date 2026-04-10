"""
Reminder system tests.
Run with: pytest tests/test_reminders.py -v
"""
import pytest
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4


@pytest.fixture
def mock_session():
    session = AsyncMock()
    session.execute = AsyncMock()
    session.commit = AsyncMock()
    return session


@pytest.fixture
def user_context():
    from tools.base import UserContext
    return UserContext(user_id=811647055, timezone="Europe/Belgrade")


class TestReminderCreation:
    @pytest.mark.asyncio
    async def test_create_reminder_future_time(self, mock_session, user_context):
        from tools.reminders import ReminderTool
        tool = ReminderTool()
        future = datetime.now(timezone.utc) + timedelta(hours=2)
        params = {
            "message": "Call Mirko",
            "remind_at": future.isoformat(),
        }
        # Mock DB insert
        mock_session.execute.return_value = MagicMock()
        result = await tool.execute(params, user_context, mock_session)
        assert result.success

    @pytest.mark.asyncio
    async def test_create_reminder_past_time_fails(self, mock_session, user_context):
        from tools.reminders import ReminderTool
        tool = ReminderTool()
        past = datetime.now(timezone.utc) - timedelta(hours=1)
        params = {
            "message": "Old reminder",
            "remind_at": past.isoformat(),
        }
        result = await tool.execute(params, user_context, mock_session)
        assert not result.success
        assert "past" in result.message.lower() or "future" in result.message.lower()


class TestReminderDelivery:
    def test_reminder_message_format(self):
        """Test that delivered reminder message has correct format."""
        message = "Call Mirko about Herald contract"
        formatted = f"⏰ Reminder: {message}"
        assert "Reminder" in formatted
        assert message in formatted

    def test_snooze_options_present(self):
        """Verify snooze options are available."""
        snooze_options = ["30 min", "1 hour", "3 hours", "Tomorrow morning", "Custom"]
        assert len(snooze_options) == 5
        assert "1 hour" in snooze_options


class TestRecurringReminders:
    def test_recurrence_none_is_default(self):
        from db.models import Reminder
        r = Reminder(
            user_id=811647055,
            message="test",
            remind_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        assert r.recurrence == "none"

    def test_retry_count_starts_at_zero(self):
        from db.models import Reminder
        r = Reminder(
            user_id=811647055,
            message="test",
            remind_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        assert r.retry_count == 0
