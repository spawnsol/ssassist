from typing import Dict, Any, List, Optional
from datetime import datetime, date
from tools.base import ToolResult


class MessageFormatter:
    """Formats tool results and data into user-friendly messages."""
    
    @staticmethod
    def format_tool_result(tool_result: ToolResult) -> str:
        """Format a tool result into a user message."""
        if not tool_result.success:
            return f"❌ {tool_result.message}"
        
        message = f"✅ {tool_result.message}"
        
        if tool_result.data and tool_result.requires_followup:
            if tool_result.followup_message:
                message += f"\n\n{tool_result.followup_message}"
        
        return message
    
    @staticmethod
    def format_task_list(tasks: List[Dict[str, Any]]) -> str:
        """Format a list of tasks with priority indicators."""
        if not tasks:
            return "📝 No tasks found."
        
        message = f"📝 *Your Tasks* ({len(tasks)})\n\n"
        
        for task in tasks:
            status_emoji = "✅" if task["status"] == "completed" else "⏳"
            
            # Priority emoji mapping: 1=🔴, 2=🟠, 3=🟡, 4-5=⚪
            priority_emoji = ""
            if task.get("priority"):
                priority = task["priority"]
                if priority == 1:
                    priority_emoji = "🔴"
                elif priority == 2:
                    priority_emoji = "🟠"
                elif priority == 3:
                    priority_emoji = "🟡"
                else:  # 4 or 5
                    priority_emoji = "⚪"
            
            title = task["title"][:50] + "..." if len(task["title"]) > 50 else task["title"]
            
            message += f"{status_emoji} {priority_emoji} *{title}*\n"
            
            # Add description if available and short
            if task.get("description") and len(task["description"]) <= 60:
                message += f"   💬 {task['description']}\n"
            
            if task.get("project"):
                message += f"   🗂 {task['project']}\n"
            
            if task.get("due_date"):
                due_date = datetime.fromisoformat(task["due_date"])
                now = datetime.now()
                
                if due_date.date() == now.date():
                    time_str = f"Today at {due_date.strftime('%H:%M')}"
                elif due_date.date() == (now + timedelta(days=1)).date():
                    time_str = f"Tomorrow at {due_date.strftime('%H:%M')}"
                elif due_date < now:
                    time_str = f"⚠️ Overdue ({due_date.strftime('%b %d')})"
                else:
                    time_str = f"Due {due_date.strftime('%b %d')}"
                
                message += f"   📅 {time_str}\n"
            
            message += "\n"
        
        return message.strip()
    
    @staticmethod
    def format_reminder_list(reminders: List[Dict[str, Any]]) -> str:
        """Format a list of reminders with Europe/Belgrade time display."""
        if not reminders:
            return "⏰ No reminders found."
        
        message = f"⏰ *Your Reminders* ({len(reminders)})\n\n"
        
        try:
            from zoneinfo import ZoneInfo
            belgrade_tz = ZoneInfo("Europe/Belgrade")
        except ImportError:
            import pytz
            belgrade_tz = pytz.timezone("Europe/Belgrade")
        now = datetime.now(belgrade_tz)
        today = now.date()
        
        for reminder in reminders:
            status_emoji = "🔔" if reminder["status"] == "pending" else "✅"
            remind_time = datetime.fromisoformat(reminder["remind_at"])
            
            # Convert to Belgrade time for display
            if remind_time.tzinfo is None:
                remind_time = remind_time.replace(tzinfo=belgrade_tz)
            else:
                remind_time = remind_time.astimezone(belgrade_tz)
            
            # Format time relative to today in Belgrade timezone
            if remind_time.date() == today:
                time_str = f"Today at {remind_time.strftime('%H:%M')}"
            elif remind_time.date() == (today + timedelta(days=1)):
                time_str = f"Tomorrow at {remind_time.strftime('%H:%M')}"
            elif remind_time < now:
                time_str = f"⚠️ Missed ({remind_time.strftime('%b %d at %H:%M')})"
            else:
                time_str = remind_time.strftime("%b %d at %H:%M")
            
            message += f"{status_emoji} *{reminder['message'][:50]}{'...' if len(reminder['message']) > 50 else ''}*\n"
            message += f"   📅 {time_str}\n"
            
            if reminder.get("recurrence") and reminder["recurrence"] != "none":
                message += f"   🔄 {reminder['recurrence'].title()}\n"
            
            message += "\n"
        
        return message.strip()
    
    @staticmethod
    def format_notes_list(notes: List[Dict[str, Any]]) -> str:
        """Format a list of notes with truncated previews."""
        if not notes:
            return "📄 No notes found."
        
        message = f"📄 *Your Notes* ({len(notes)})\n\n"
        
        for note in notes:
            # Truncate content to reasonable preview length
            content = note["content"]
            if len(content) > 80:
                content = content[:80] + "..."
            
            # Replace line breaks with spaces for better display
            content = content.replace('\n', ' ').replace('\r', ' ')
            
            created = datetime.fromisoformat(note["created_at"]).strftime("%b %d")
            
            message += f"📝 *{content}*\n"
            message += f"   📅 {created}"
            
            if note.get("tags") and len(note["tags"]) > 0:
                tags = " ".join([f"#{tag}" for tag in note["tags"][:3]])  # Show max 3 tags
                if len(note["tags"]) > 3:
                    tags += f" +{len(note['tags']) - 3}"
                message += f"   🏷 {tags}"
            
            if note.get("project"):
                message += f"   🗂 {note['project']}"
            
            message += "\n\n"
        
        return message.strip()
    
    @staticmethod
    def format_finance_summary(summary_data: Dict[str, Any]) -> str:
        """Format financial summary."""
        summary = summary_data.get("summary", {})
        period = summary_data.get("period", "month")
        
        if not summary:
            return f"💰 No financial data for this {period}."
        
        message = f"💰 *Financial Summary - {period.title()}*\n\n"
        
        for currency, data in summary.items():
            message += f"*{currency}*\n"
            message += f"📈 Income: {data['income']:.2f}\n"
            message += f"📉 Expenses: {data['expense']:.2f}\n"
            message += f"💼 Investments: {data['investment']:.2f}\n"
            
            net = data['net']
            net_emoji = "✅" if net >= 0 else "❌"
            message += f"{net_emoji} Net: {net:.2f}\n\n"
        
        return message.strip()
    
    @staticmethod
    def format_transaction_list(transactions: List[Dict[str, Any]]) -> str:
        """Format a list of financial transactions."""
        if not transactions:
            return "💳 No transactions found."
        
        message = f"💳 *Recent Transactions* ({len(transactions)})\n\n"
        
        for transaction in transactions:
            type_emoji = {
                "income": "📈",
                "expense": "📉",
                "investment": "💼",
                "transfer": "🔄"
            }.get(transaction["type"], "💳")
            
            amount = float(transaction["amount"])
            currency = transaction["currency"]
            description = transaction["description"][:40] + "..." if len(transaction["description"]) > 40 else transaction["description"]
            trans_date = datetime.fromisoformat(transaction["date"]).strftime("%b %d")
            
            message += f"{type_emoji} *{amount:.2f} {currency}* - {description}\n"
            message += f"   📅 {trans_date}"
            
            if transaction.get("category"):
                message += f"   📂 {transaction['category']}"
            
            message += "\n\n"
        
        return message.strip()
    
    @staticmethod
    def format_contact_list(contacts: List[Dict[str, Any]]) -> str:
        """Format a list of contacts."""
        if not contacts:
            return "👥 No contacts found."
        
        message = f"👥 *Your Contacts* ({len(contacts)})\n\n"
        
        for contact in contacts:
            name = contact["name"]
            message += f"👤 *{name}*\n"
            
            if contact.get("relationship"):
                message += f"   🤝 {contact['relationship']}\n"
            
            if contact.get("company"):
                message += f"   🏢 {contact['company']}\n"
            
            if contact.get("birthday"):
                birthday = datetime.fromisoformat(contact["birthday"]).strftime("%b %d")
                message += f"   🎂 {birthday}\n"
            
            message += "\n"
        
        return message.strip()
    
    @staticmethod
    def format_birthdays_list(birthdays: List[Dict[str, Any]]) -> str:
        """Format upcoming birthdays list."""
        if not birthdays:
            return "🎂 No upcoming birthdays."
        
        message = f"🎂 *Upcoming Birthdays* ({len(birthdays)})\n\n"
        
        for birthday in birthdays:
            name = birthday["name"]
            days_until = birthday["days_until"]
            
            if days_until == 0:
                time_str = "Today! 🎉"
            elif days_until == 1:
                time_str = "Tomorrow"
            else:
                time_str = f"In {days_until} days"
            
            message += f"🎂 *{name}* - {time_str}\n"
            
            if birthday.get("relationship"):
                message += f"   🤝 {birthday['relationship']}\n"
            
            message += "\n"
        
        return message.strip()
    
    @staticmethod
    def format_document_results(results: List[Dict[str, Any]]) -> str:
        """Format document search results."""
        if not results:
            return "📄 No documents found matching your query."
        
        message = f"📄 *Document Search Results* ({len(results)})\n\n"
        
        for result in results:
            doc_name = result["document_name"]
            content = result["chunk_content"][:150] + "..." if len(result["chunk_content"]) > 150 else result["chunk_content"]
            relevance = result.get("relevance_score", 0.5)
            
            message += f"📄 *{doc_name}*\n"
            message += f"   📝 {content}\n"
            message += f"   ⭐ Relevance: {relevance:.1%}\n"
            
            if result.get("folder_path"):
                message += f"   📁 {result['folder_path']}\n"
            
            message += "\n"
        
        return message.strip()
    
    @staticmethod
    def format_help_message() -> str:
        """Complete command reference for the assistant."""
        return """🤖 *Spawn Personal Assistant*

*🎤 Voice Messages*
Just send a voice note - I'll transcribe and understand what you need!

*📝 Tasks*
• "Create task: Call client tomorrow" - Add new task
• "List my tasks" or /tasks - Show pending tasks
• "Mark task [ID] as done" - Complete task
• "Update task [ID] priority to urgent" - Update task

*⏰ Reminders*
• "Remind me to review proposal at 3pm" - Set reminder
• "Remind me in 2 hours" - Quick reminder
• "List my reminders" or /reminders - Show reminders

*📄 Notes*
• "Note: Great meeting with Sarah about project X" - Save note
• "Search notes for: project updates" - Find notes
• /notes - Recent notes

*💰 Finance*
• "Spent 25 EUR on lunch" - Log expense  
• "Earned 1500 EUR salary" - Log income
• /finance - Monthly summary

*👥 Contacts*
• "Add contact: John Smith, CEO at TechCorp"
• /contacts - List contacts
• /birthdays - Upcoming birthdays

*📊 Daily Operations*
• /briefing - Generate daily briefing
• /news - Market digest
• /research <topic> - Research request
• /docs <query> - Search documents
• /sync - Google Drive sync

*⚙️ System*
• /start - Welcome message
• /help - This help
• /status - System health
• /goals - View goals
• /reflect - Weekly reflection

*Natural Language Examples:*
• "What's urgent today?"
• "Set reminder for end of week"
• "Take note: client prefers email over calls"
• "I spent 45 euros on groceries"
• "Research latest AI trends in Serbia"

🎯 *Pro tip:* Just talk naturally - I understand context and intent!"""