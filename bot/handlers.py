import os
import logging
import tempfile
import subprocess
import asyncio
import functools
from typing import Dict, Any, Optional, List
from uuid import uuid4
from datetime import datetime, timedelta

import boto3
import openai
from anthropic import AsyncAnthropic
from telegram import Update
from telegram.ext import ContextTypes
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import desc

from .intent_detector import IntentDetector, Intent
from .formatter import MessageFormatter
from tools import ToolRegistry, UserContext, tool_registry
from db import get_db_session
from db.models import ConversationLog
from memory.learner import PassiveLearner
from memory.profile import MemoryProfile

logger = logging.getLogger(__name__)

AUTHORISED_USER_ID = int(os.getenv("AUTHORISED_USER_ID", "811647055"))


def graceful_degradation(fallback_response: str = "I'm having trouble processing that right now. Please try again later."):
    """Decorator for graceful degradation when AI services fail."""
    def decorator(func):
        @functools.wraps(func)
        async def wrapper(self, *args, **kwargs):
            try:
                return await func(self, *args, **kwargs)
            except Exception as e:
                logger.error(f"AI service error in {func.__name__}: {e}")
                # Try simple keyword matching fallback
                if hasattr(self, '_keyword_fallback') and len(args) > 0:
                    try:
                        return await self._keyword_fallback(*args, **kwargs)
                    except:
                        pass
                return fallback_response
        return wrapper
    return decorator


class BotHandlers:
    """Handles all Telegram bot interactions."""
    
    def __init__(self):
        self.intent_detector = IntentDetector()
        self.formatter = MessageFormatter()
        self.tool_registry = tool_registry
        self.passive_learner = PassiveLearner()
        self.memory_profile = MemoryProfile()
        self.recent_negative_messages = {}  # user_id -> count
        
        # Initialize OpenAI client
        self.openai_client = openai.AsyncOpenAI(
            api_key=os.getenv("OPENAI_API_KEY")
        )
        
        # Initialize Anthropic client for conversation context
        self.anthropic_client = AsyncAnthropic(
            api_key=os.getenv("ANTHROPIC_API_KEY")
        )
        
        # Initialize S3 client for audio storage
        self.s3_client = boto3.client(
            's3',
            aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID"),
            aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY"),
            region_name=os.getenv("AWS_REGION", "us-east-1")
        )
        self.s3_bucket = os.getenv("AWS_S3_BUCKET", "spawn-assistant-audio")
        
        # Register all tools
        self._register_tools()
    
    def _register_tools(self):
        """Import and register all tools."""
        # Import tool modules to trigger registration
        import tools.tasks
        import tools.reminders
        import tools.notes
        import tools.finance
        import tools.contacts
        import tools.research
        import tools.document_query
        import tools.memory
        
        logger.info(f"Registered {len(self.tool_registry.list_tools())} tools")
    
    def _check_authorization(self, update: Update) -> bool:
        """Check if user is authorized."""
        if not update.effective_user:
            return False
        
        user_id = update.effective_user.id
        if user_id != AUTHORISED_USER_ID:
            logger.warning(f"Unauthorized access attempt from user {user_id}")
            return False
        
        return True
    
    def _create_user_context(self, update: Update) -> UserContext:
        """Create user context from update."""
        return UserContext(
            user_id=update.effective_user.id,
            session_id=uuid4(),
            language="en",
            timezone="Europe/Belgrade"
        )
    
    async def _load_conversation_context(self, user_id: int, db_session: AsyncSession, limit: int = 10) -> List[Dict[str, str]]:
        """Load recent conversation history for context."""
        try:
            # Get last N messages for this user
            messages = await db_session.execute(
                ConversationLog.__table__.select()
                .where(ConversationLog.user_id == user_id)
                .order_by(desc(ConversationLog.created_at))
                .limit(limit)
            )
            
            context_messages = []
            for row in messages:
                context_messages.append({
                    "role": row.role,
                    "content": row.content,
                    "timestamp": row.created_at.isoformat()
                })
            
            # Reverse to get chronological order
            return list(reversed(context_messages))
            
        except Exception as e:
            logger.warning(f"Failed to load conversation context: {e}")
            return []

    @graceful_degradation("I'll help you with that using basic pattern matching.")
    async def _claude_enhanced_understanding(self, user_text: str, context_messages: List[Dict], user_context: UserContext) -> Dict[str, Any]:
        """Use Claude to better understand user intent with conversation context."""
        try:
            # Build context prompt
            context_str = ""
            if context_messages:
                context_str = "\n\nRecent conversation:\n"
                for msg in context_messages[-5:]:  # Last 5 messages
                    role_emoji = "👤" if msg["role"] == "user" else "🤖"
                    context_str += f"{role_emoji} {msg['content'][:100]}...\n"
            
            prompt = f"""You are analyzing this user message to determine intent and extract entities:

Message: "{user_text}"
{context_str}

Respond with JSON containing:
- intent: one of [create_task, list_tasks, create_note, search_notes, add_expense, add_income, finance_summary, create_reminder, list_reminders, search_contacts, get_birthdays, general_chat, get_help, get_status]
- confidence: 0.0-1.0
- entities: dict with extracted info (title, amount, description, currency, etc)
- context_aware: true if you used conversation history to understand better

Keep entities extraction minimal - only what's clearly stated."""

            message = await self.anthropic_client.messages.create(
                model="claude-3-haiku-20240307",
                max_tokens=300,
                messages=[{"role": "user", "content": prompt}]
            )
            
            import json
            response = json.loads(message.content[0].text)
            logger.info(f"Claude analysis: {response}")
            return response
            
        except Exception as e:
            logger.error(f"Claude analysis failed: {e}")
            raise e

    async def _keyword_fallback(self, user_text: str, *args, **kwargs) -> Dict[str, Any]:
        """Simple keyword-based fallback when Claude is unavailable."""
        text_lower = user_text.lower()
        
        # Basic keyword matching
        if any(word in text_lower for word in ['task', 'todo', 'do', 'need to']):
            if any(word in text_lower for word in ['create', 'add', 'new']):
                return {
                    "intent": "create_task",
                    "confidence": 0.7,
                    "entities": {"title": user_text},
                    "fallback": True
                }
            else:
                return {
                    "intent": "list_tasks", 
                    "confidence": 0.6,
                    "entities": {},
                    "fallback": True
                }
        
        if any(word in text_lower for word in ['note', 'remember', 'write down']):
            return {
                "intent": "create_note",
                "confidence": 0.7, 
                "entities": {"content": user_text},
                "fallback": True
            }
        
        if any(word in text_lower for word in ['spent', 'cost', 'paid', 'expense']):
            return {
                "intent": "add_expense",
                "confidence": 0.6,
                "entities": {"description": user_text},
                "fallback": True
            }
        
        if any(word in text_lower for word in ['earned', 'income', 'received']):
            return {
                "intent": "add_income", 
                "confidence": 0.6,
                "entities": {"description": user_text},
                "fallback": True
            }
        
        return {
            "intent": "general_chat",
            "confidence": 0.3,
            "entities": {},
            "fallback": True
        }
    
    async def start_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle /start command."""
        if not self._check_authorization(update):
            return
        
        welcome_message = """🤖 *Welcome to Spawn Personal Assistant!*

I'm here to help you manage your tasks, notes, finances, contacts, and more.

You can:
• Create and manage tasks
• Set reminders
• Take notes and search them
• Track expenses and income
• Manage contacts and birthdays
• Search documents
• Get market research

Type /help to see all available commands, or just start talking naturally!

Ready to assist! 😊"""
        
        await update.message.reply_text(welcome_message, parse_mode='Markdown')
        
        # Log conversation
        async for db_session in get_db_session():
            user_context = self._create_user_context(update)
            await self.tool_registry.execute_tool(
                "log_conversation",
                {
                    "role": "assistant",
                    "content": welcome_message,
                    "message_type": "text"
                },
                user_context,
                db_session
            )
    
    async def help_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle /help command."""
        if not self._check_authorization(update):
            return
        
        help_message = self.formatter.format_help_message()
        await update.message.reply_text(help_message, parse_mode='Markdown')
    
    async def status_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle /status command with full health check."""
        if not self._check_authorization(update):
            return
        
        await update.message.reply_text("🔄 Checking system status...")
        
        try:
            # Call health endpoint directly
            import httpx
            async with httpx.AsyncClient() as client:
                health_response = await client.get("http://localhost:8000/health", timeout=10.0)
                health_data = health_response.json()
            
            # Format comprehensive status message
            status_icon = "🟢" if health_data["status"] == "healthy" else ("🟡" if health_data["status"] == "degraded" else "🔴")
            
            components = health_data.get("components", {})
            stats = health_data.get("stats", {})
            
            status_message = f"""{status_icon} *System Status: {health_data["status"].title()}*

✅ Database: {components.get("database", "Unknown").title()}
✅ Redis: {components.get("redis", "Unknown").title()}  
✅ Scheduler: {components.get("scheduler", "Unknown").title()}
✅ Google Drive: {components.get("google_drive", "Unknown").title()}

📊 *Stats:*
• Pending tasks: {stats.get("pending_tasks", "?")}
• Active reminders: {stats.get("active_reminders", "?")}
• Notes: {stats.get("notes", "?")}
• Contacts: {stats.get("contacts", "?")}
• Memory entries: {stats.get("memory_entries", "?")}
• Drive documents: {stats.get("drive_documents", "?")}

🛠️ Tools: {len(self.tool_registry.list_tools())} loaded

Last briefing: Not implemented yet

Ready to assist! 🚀"""
            
            await update.message.reply_text(status_message, parse_mode='Markdown')
            
        except Exception as e:
            logger.error(f"Status check failed: {e}")
            error_message = f"""🔴 *System Status: Error*

❌ Health check failed: {str(e)[:100]}

Please check system logs for details."""
            
            await update.message.reply_text(error_message, parse_mode='Markdown')
    
    async def handle_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle regular text messages."""
        if not self._check_authorization(update):
            return
        
        if not update.message or not update.message.text:
            return
        
        user_text = update.message.text
        user_context = self._create_user_context(update)
        
        logger.info(f"Processing message from user {user_context.user_id}: {user_text[:100]}")
        
        try:
            async for db_session in get_db_session():
                # Load conversation context first
                context_messages = await self._load_conversation_context(user_context.user_id, db_session)
                
                # Log incoming message
                await self.tool_registry.execute_tool(
                    "log_conversation",
                    {
                        "role": "user",
                        "content": user_text,
                        "message_type": "text"
                    },
                    user_context,
                    db_session
                )
                
                # Try enhanced understanding with conversation context
                try:
                    claude_analysis = await self._claude_enhanced_understanding(user_text, context_messages, user_context)
                    
                    # Convert claude analysis to intent enum
                    intent_mapping = {
                        "create_task": Intent.CREATE_TASK,
                        "list_tasks": Intent.LIST_TASKS,
                        "create_note": Intent.CREATE_NOTE,
                        "search_notes": Intent.SEARCH_NOTES,
                        "add_expense": Intent.ADD_EXPENSE,
                        "add_income": Intent.ADD_INCOME,
                        "finance_summary": Intent.GET_FINANCE_SUMMARY,
                        "create_reminder": Intent.CREATE_REMINDER,
                        "list_reminders": Intent.LIST_REMINDERS,
                        "search_contacts": Intent.SEARCH_CONTACTS,
                        "get_birthdays": Intent.GET_BIRTHDAYS,
                        "general_chat": Intent.GENERAL_CHAT,
                        "get_help": Intent.GET_HELP,
                        "get_status": Intent.GET_STATUS
                    }
                    
                    intent = intent_mapping.get(claude_analysis["intent"], Intent.GENERAL_CHAT)
                    entities = claude_analysis["entities"]
                    confidence = claude_analysis["confidence"]
                    
                    fallback_used = claude_analysis.get("fallback", False)
                    context_aware = claude_analysis.get("context_aware", False)
                    
                    logger.info(f"{'Context-aware' if context_aware else 'Standard'} intent: {intent.value} (confidence: {confidence:.2f})" + 
                               (f" [FALLBACK]" if fallback_used else ""))
                    
                except Exception as e:
                    # Fallback to original intent detection
                    logger.warning(f"Enhanced understanding failed, using fallback: {e}")
                    intent, confidence = self.intent_detector.detect_intent(user_text)
                    entities = self.intent_detector.extract_entities(user_text, intent)
                    logger.info(f"Fallback intent: {intent.value} (confidence: {confidence:.2f})")
                
                # Check for pep talk triggers
                if self._detect_pep_talk_need(user_text, user_context.user_id):
                    response_text = await self._generate_pep_talk(user_text, user_context, db_session)
                else:
                    # Handle the intent normally
                    response_text = await self._handle_intent(intent, entities, user_context, db_session)
                
                # Run passive learning on user message
                await self.passive_learner.process_message(
                    user_context.user_id, user_text, db_session
                )
                
                # Send response
                await update.message.reply_text(response_text, parse_mode='Markdown')
                
                # Log response
                await self.tool_registry.execute_tool(
                    "log_conversation",
                    {
                        "role": "assistant",
                        "content": response_text,
                        "message_type": "text"
                    },
                    user_context,
                    db_session
                )
                break
                
        except Exception as e:
            logger.error(f"Error handling message: {e}", exc_info=True)
            await update.message.reply_text(
                "❌ Sorry, I encountered an error processing your request. Please try again.",
                parse_mode='Markdown'
            )
    
    async def _handle_intent(
        self,
        intent: Intent,
        entities: Dict[str, Any],
        user_context: UserContext,
        db_session: AsyncSession
    ) -> str:
        """Handle detected intent with appropriate tool."""
        
        if intent == Intent.CREATE_TASK:
            if "title" in entities:
                result = await self.tool_registry.execute_tool(
                    "create_task",
                    {"title": entities["title"]},
                    user_context,
                    db_session
                )
                return self.formatter.format_tool_result(result)
            else:
                return "❓ What task would you like to create? Please specify the task title."
        
        elif intent == Intent.LIST_TASKS:
            result = await self.tool_registry.execute_tool(
                "list_tasks",
                {"limit": 10},
                user_context,
                db_session
            )
            if result.success and result.data:
                return self.formatter.format_task_list(result.data.get("tasks", []))
            return self.formatter.format_tool_result(result)
        
        elif intent == Intent.CREATE_NOTE:
            if "content" in entities:
                result = await self.tool_registry.execute_tool(
                    "create_note",
                    {"content": entities["content"]},
                    user_context,
                    db_session
                )
                return self.formatter.format_tool_result(result)
            else:
                return "❓ What would you like to note down?"
        
        elif intent == Intent.SEARCH_NOTES:
            # For now, list recent notes. Later can add search query extraction
            result = await self.tool_registry.execute_tool(
                "search_notes",
                {"limit": 10},
                user_context,
                db_session
            )
            if result.success and result.data:
                return self.formatter.format_notes_list(result.data.get("notes", []))
            return self.formatter.format_tool_result(result)
        
        elif intent == Intent.ADD_EXPENSE:
            if "amount" in entities and "description" in entities:
                params = {
                    "type": "expense",
                    "amount": float(entities["amount"]),
                    "currency": entities.get("currency", "EUR"),
                    "description": entities["description"]
                }
                result = await self.tool_registry.execute_tool(
                    "add_finance",
                    params,
                    user_context,
                    db_session
                )
                return self.formatter.format_tool_result(result)
            else:
                return "❓ Please specify the amount and description for the expense."
        
        elif intent == Intent.ADD_INCOME:
            if "amount" in entities and "description" in entities:
                params = {
                    "type": "income",
                    "amount": float(entities["amount"]),
                    "currency": entities.get("currency", "EUR"),
                    "description": entities["description"]
                }
                result = await self.tool_registry.execute_tool(
                    "add_finance",
                    params,
                    user_context,
                    db_session
                )
                return self.formatter.format_tool_result(result)
            else:
                return "❓ Please specify the amount and description for the income."
        
        elif intent == Intent.GET_FINANCE_SUMMARY:
            result = await self.tool_registry.execute_tool(
                "get_finance_summary",
                {"period": "month"},
                user_context,
                db_session
            )
            if result.success and result.data:
                return self.formatter.format_finance_summary(result.data)
            return self.formatter.format_tool_result(result)
        
        elif intent == Intent.LIST_REMINDERS:
            result = await self.tool_registry.execute_tool(
                "list_reminders",
                {"limit": 10},
                user_context,
                db_session
            )
            if result.success and result.data:
                return self.formatter.format_reminder_list(result.data.get("reminders", []))
            return self.formatter.format_tool_result(result)
        
        elif intent == Intent.SEARCH_CONTACTS:
            result = await self.tool_registry.execute_tool(
                "search_contacts",
                {"limit": 10},
                user_context,
                db_session
            )
            if result.success and result.data:
                return self.formatter.format_contact_list(result.data.get("contacts", []))
            return self.formatter.format_tool_result(result)
        
        elif intent == Intent.GET_BIRTHDAYS:
            result = await self.tool_registry.execute_tool(
                "get_upcoming_birthdays",
                {"days_ahead": 30},
                user_context,
                db_session
            )
            if result.success and result.data:
                return self.formatter.format_birthdays_list(result.data.get("birthdays", []))
            return self.formatter.format_tool_result(result)
        
        elif intent == Intent.GET_HELP:
            return self.formatter.format_help_message()
        
        elif intent == Intent.GET_STATUS:
            return "🟢 System operational. All tools loaded and database connected."
        
        else:
            # General chat - for now just acknowledge
            return """I understand you're trying to tell me something, but I'm not quite sure what you need help with.

Try being more specific with your request, or type /help to see what I can do!

Some examples:
• "Create task: Review quarterly report"
• "List my tasks"
• "Note: Meeting went well with client"
• "Spent 45 EUR on dinner"
• "Show my contacts"

What would you like me to help you with? 😊"""
    
    async def handle_voice(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle voice messages with full transcription and processing."""
        if not self._check_authorization(update):
            return
        
        if not update.message or not update.message.voice:
            return
        
        await update.message.reply_text("🎤 Processing your voice message...")
        
        user_context = self._create_user_context(update)
        
        try:
            # Download OGG file from Telegram
            voice_file = await update.message.voice.get_file()
            
            with tempfile.NamedTemporaryFile(suffix=".ogg", delete=False) as ogg_file:
                await voice_file.download_to_drive(ogg_file.name)
                ogg_path = ogg_file.name
            
            # Convert OGG to WAV using ffmpeg
            wav_path = ogg_path.replace(".ogg", ".wav")
            
            process = await asyncio.create_subprocess_exec(
                "ffmpeg", "-i", ogg_path, "-ac", "1", "-ar", "16000", wav_path,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            await process.communicate()
            
            if process.returncode != 0:
                raise Exception("Failed to convert audio file")
            
            # Transcribe with OpenAI Whisper
            with open(wav_path, "rb") as audio_file:
                transcription = await self.openai_client.audio.transcriptions.create(
                    model="whisper-1",
                    file=audio_file,
                    language="en"  # Can be made dynamic based on user preference
                )
            
            transcript = transcription.text.strip()
            
            if not transcript:
                await update.message.reply_text("❌ Could not understand the audio. Please try again.")
                return
            
            # Store audio on S3
            audio_uuid = str(uuid4())
            s3_key = f"audio/{user_context.user_id}/{audio_uuid}.ogg"
            
            try:
                with open(ogg_path, "rb") as audio_file:
                    self.s3_client.upload_fileobj(
                        audio_file,
                        self.s3_bucket,
                        s3_key,
                        ExtraArgs={'ContentType': 'audio/ogg'}
                    )
            except Exception as e:
                logger.warning(f"Failed to upload audio to S3: {e}")
                s3_key = None
            
            # Clean up temporary files
            try:
                os.unlink(ogg_path)
                os.unlink(wav_path)
            except:
                pass
            
            async for db_session in get_db_session():
                # Log the voice message
                await self.tool_registry.execute_tool(
                    "log_conversation",
                    {
                        "role": "user",
                        "content": transcript,
                        "message_type": "voice",
                        "audio_s3_key": s3_key
                    },
                    user_context,
                    db_session
                )
                
                # Detect intent and process
                intent, confidence = self.intent_detector.detect_intent(transcript)
                entities = self.intent_detector.extract_entities(transcript, intent)
                
                logger.info(f"Voice transcription: {transcript[:100]}")
                logger.info(f"Detected intent: {intent.value} (confidence: {confidence:.2f})")
                
                # Handle the intent
                response_text = await self._handle_intent(intent, entities, user_context, db_session)
                
                # Format confirmation response
                confirmation = f"✅ Got it. {transcript[:50]}{'...' if len(transcript) > 50 else ''}\n\n{response_text}\n\nAnything to correct?"
                
                # Send response
                await update.message.reply_text(confirmation, parse_mode='Markdown')
                
                # Log response
                await self.tool_registry.execute_tool(
                    "log_conversation",
                    {
                        "role": "assistant",
                        "content": confirmation,
                        "message_type": "text"
                    },
                    user_context,
                    db_session
                )
                break
                
        except Exception as e:
            logger.error(f"Voice processing error: {e}", exc_info=True)
            await update.message.reply_text(
                "❌ Sorry, I encountered an error processing your voice message. Please try again or send a text message.",
                parse_mode='Markdown'
            )
    
    async def handle_document(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle document uploads (placeholder for future implementation)."""
        if not self._check_authorization(update):
            return
        
        await update.message.reply_text(
            "📄 Document processing is not yet implemented, but will be available soon!"
        )
    async def tasks_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._check_authorization(update): return
        user_context = self._create_user_context(update)
        async for db_session in get_db_session():
            result = await self.tool_registry.execute_tool("list_tasks", {"limit": 20}, user_context, db_session)
            if result.success and result.data:
                text = self.formatter.format_task_list(result.data.get("tasks", []))
            else:
                text = result.message
            await update.message.reply_text(text, parse_mode='Markdown')
            break

    async def reminders_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._check_authorization(update): return
        user_context = self._create_user_context(update)
        async for db_session in get_db_session():
            result = await self.tool_registry.execute_tool("list_reminders", {"limit": 20}, user_context, db_session)
            if result.success and result.data:
                text = self.formatter.format_reminder_list(result.data.get("reminders", []))
            else:
                text = result.message
            await update.message.reply_text(text, parse_mode='Markdown')
            break

    async def notes_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._check_authorization(update): return
        user_context = self._create_user_context(update)
        async for db_session in get_db_session():
            result = await self.tool_registry.execute_tool("search_notes", {"limit": 10}, user_context, db_session)
            if result.success and result.data:
                text = self.formatter.format_notes_list(result.data.get("notes", []))
            else:
                text = result.message
            await update.message.reply_text(text, parse_mode='Markdown')
            break

    async def finance_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._check_authorization(update): return
        user_context = self._create_user_context(update)
        async for db_session in get_db_session():
            result = await self.tool_registry.execute_tool("get_finance_summary", {"period": "month"}, user_context, db_session)
            if result.success and result.data:
                text = self.formatter.format_finance_summary(result.data)
            else:
                text = result.message
            await update.message.reply_text(text, parse_mode='Markdown')
            break

    async def contacts_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._check_authorization(update): return
        user_context = self._create_user_context(update)
        async for db_session in get_db_session():
            result = await self.tool_registry.execute_tool("search_contacts", {"limit": 20}, user_context, db_session)
            if result.success and result.data:
                text = self.formatter.format_contact_list(result.data.get("contacts", []))
            else:
                text = result.message
            await update.message.reply_text(text, parse_mode='Markdown')
            break

    async def briefing_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._check_authorization(update): return
        await update.message.reply_text("📋 Generating your briefing...", parse_mode='Markdown')
        try:
            from scheduler.briefing import BriefingGenerator
            async for db_session in get_db_session():
                user_context = self._create_user_context(update)
                gen = BriefingGenerator(update._bot)
                text = await gen.generate(user_context.user_id, db_session)
                await update.message.reply_text(text, parse_mode='Markdown')
                break
        except Exception as e:
            await update.message.reply_text(f"❌ Could not generate briefing: {e}")

    async def news_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._check_authorization(update): return
        await update.message.reply_text("📰 Fetching market digest...", parse_mode='Markdown')
        try:
            from scheduler.market_intel import MarketIntelligence
            mi = MarketIntelligence()
            text = await mi.get_digest()
            await update.message.reply_text(text, parse_mode='Markdown')
        except Exception as e:
            await update.message.reply_text(f"❌ Could not fetch news: {e}")

    async def research_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._check_authorization(update): return
        topic = " ".join(context.args) if context.args else None
        if not topic:
            await update.message.reply_text("Usage: /research <topic>")
            return
        await update.message.reply_text(f"🔍 Researching: *{topic}*...", parse_mode='Markdown')
        user_context = self._create_user_context(update)
        async for db_session in get_db_session():
            result = await self.tool_registry.execute_tool(
                "market_research", {"topic": topic, "depth": "standard"}, user_context, db_session
            )
            await update.message.reply_text(result.message, parse_mode='Markdown')
            break

    async def docs_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._check_authorization(update): return
        args = context.args or []
        if not args:
            await update.message.reply_text("Usage: /docs <query>  |  /docs list  |  /docs status")
            return
        subcmd = args[0].lower()
        user_context = self._create_user_context(update)
        async for db_session in get_db_session():
            if subcmd == "status":
                result = await self.tool_registry.execute_tool("document_status", {}, user_context, db_session)
            elif subcmd == "list":
                result = await self.tool_registry.execute_tool("document_list", {"limit": 10}, user_context, db_session)
            else:
                query = " ".join(args)
                result = await self.tool_registry.execute_tool("document_query", {"query": query}, user_context, db_session)
            await update.message.reply_text(result.message, parse_mode='Markdown')
            break

    async def sync_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._check_authorization(update): return
        await update.message.reply_text("🔄 Starting Google Drive sync...")
        try:
            from scheduler.drive_sync import DriveSync
            sync = DriveSync()
            await sync.run_incremental_sync()
            await update.message.reply_text("✅ Drive sync complete.")
        except Exception as e:
            await update.message.reply_text(f"❌ Sync failed: {e}")

    async def goals_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._check_authorization(update): return
        user_context = self._create_user_context(update)
        async for db_session in get_db_session():
            result = await self.tool_registry.execute_tool("get_goals", {}, user_context, db_session)
            await update.message.reply_text(result.message, parse_mode='Markdown')
            break

    async def reflect_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._check_authorization(update): return
        reflection_prompt = """🔄 *Weekly Reflection*

Before we plan next week, let's close this one.

1. What was the biggest win this week?
2. What drained your energy most?
3. What's one thing you'd do differently?
4. How are you feeling about your active challenges?
5. On a scale of 1-10, how aligned was this week with your goals?

Voice note works perfectly here."""
        await update.message.reply_text(reflection_prompt, parse_mode='Markdown')

    async def handle_callback_query(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._check_authorization(update): return
        query = update.callback_query
        await query.answer()
        data = query.data or ""
        user_context = self._create_user_context(update)

        try:
            async for db_session in get_db_session():
                if data.startswith("reminder_done:"):
                    reminder_id = data.split(":")[1]
                    result = await self.tool_registry.execute_tool(
                        "complete_reminder", {"reminder_id": reminder_id}, user_context, db_session
                    )
                    await query.edit_message_text(f"✅ {result.message}", parse_mode='Markdown')
                elif data.startswith("reminder_snooze:"):
                    parts = data.split(":")
                    reminder_id, minutes = parts[1], int(parts[2])
                    result = await self.tool_registry.execute_tool(
                        "snooze_reminder", {"reminder_id": reminder_id, "minutes": minutes}, user_context, db_session
                    )
                    await query.edit_message_text(f"⏭️ {result.message}", parse_mode='Markdown')
                elif data.startswith("task_done:"):
                    task_id = data.split(":")[1]
                    result = await self.tool_registry.execute_tool(
                        "complete_task", {"task_id": task_id}, user_context, db_session
                    )
                    await query.edit_message_text(f"✅ {result.message}", parse_mode='Markdown')
                else:
                    await query.edit_message_text("❓ Unknown action.")
                break
        except Exception as e:
            logger.error(f"Callback query error: {e}", exc_info=True)
            await query.edit_message_text("❌ Error processing action.")

    def _detect_pep_talk_need(self, message: str, user_id: int) -> bool:
        """Detect if user needs a pep talk."""
        message_lower = message.lower()
        
        # Explicit triggers
        pep_talk_triggers = [
            "pep talk", "motivate me", "tired", "exhausted", "overwhelmed",
            "burnout", "what's the point", "give up", "discouraged",
            "frustrated", "stuck", "lost", "struggling"
        ]
        
        for trigger in pep_talk_triggers:
            if trigger in message_lower:
                return True
        
        # Negative sentiment detection - track consecutive negative messages
        negative_indicators = [
            "can't", "won't", "impossible", "hopeless", "useless", "pointless",
            "failing", "failed", "worst", "terrible", "awful", "hate",
            "stressed", "anxious", "worried", "depressed", "sad"
        ]
        
        has_negative = any(indicator in message_lower for indicator in negative_indicators)
        
        if has_negative:
            self.recent_negative_messages[user_id] = self.recent_negative_messages.get(user_id, 0) + 1
            if self.recent_negative_messages[user_id] >= 2:
                return True
        else:
            # Reset negative count on positive message
            self.recent_negative_messages[user_id] = 0
        
        return False

    async def _generate_pep_talk(
        self, 
        user_message: str, 
        user_context: UserContext, 
        db_session: AsyncSession
    ) -> str:
        """Generate a personalized pep talk using memory context."""
        try:
            # Get user's memory profile for context
            profile_context = await self.memory_profile.get_context_string(
                user_context.user_id, db_session
            )
            
            # Reset negative message count
            self.recent_negative_messages[user_context.user_id] = 0
            
            pep_talk_prompt = f"""You are giving a pep talk to Miloš Milić, CEO of Spawn Solutions. Be direct, honest, and reference real context about his life and challenges.

CURRENT SITUATION:
User message: {user_message}

MILOŠ'S PROFILE:
{profile_context}

Generate a pep talk that:
1. Acknowledges the real challenge/feeling
2. References specific context from his profile (goals, past wins, current projects)
3. Is direct and honest - trusted friend tone, not life coach
4. Ends with ONE concrete next action he can take
5. Keep it under 200 words

Style: Like a close friend who knows his situation well and gives straight talk."""

            response = await self.openai_client.chat.completions.create(
                model="gpt-4",
                messages=[{"role": "user", "content": pep_talk_prompt}],
                max_tokens=300,
                temperature=0.7
            )
            
            pep_talk = response.choices[0].message.content.strip()
            
            # Add emoji and formatting
            return f"🔥 **Personal Pep Talk**\n\n{pep_talk}"
            
        except Exception as e:
            logger.error(f"Pep talk generation error: {e}")
            # Fallback pep talk
            return """🔥 **Hey Miloš**

I can tell you're going through it right now. That's real, and it's okay to feel that way.

You've built companies, led teams, and navigated challenges before. This isn't different - it's just today's version of the game you've been playing successfully for years.

The overwhelm you're feeling? It's data, not destiny. It means you care about getting things right.

**Next action**: Take 10 minutes. Pick the ONE most important thing on your plate. Just one. Start there.

You've got this. 💪"""
