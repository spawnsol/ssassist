import os
import logging
import hmac
import hashlib
import json
import asyncio
import functools
from typing import Optional

from fastapi import FastAPI, Request, HTTPException, Depends
from fastapi.responses import JSONResponse
from telegram import Update
from telegram.ext import Application, MessageHandler, CommandHandler, filters

from db.session import init_db, close_db
from bot.handlers import BotHandlers

# Configure logging
logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)

logger = logging.getLogger(__name__)

# Initialize FastAPI app
app = FastAPI(
    title="Spawn Personal Assistant",
    description="AI-powered personal assistant for Miloš Milić",
    version="1.0.0"
)

# Retry decorator for DB operations
def retry_db_operation(max_retries: int = 3, delay: float = 1.0, backoff: float = 2.0):
    """Retry decorator with exponential backoff."""
    def decorator(func):
        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            for attempt in range(max_retries):
                try:
                    return await func(*args, **kwargs)
                except Exception as e:
                    if attempt == max_retries - 1:
                        raise e
                    
                    wait_time = delay * (backoff ** attempt)
                    logger.warning(f"DB operation failed (attempt {attempt + 1}/{max_retries}): {e}. Retrying in {wait_time:.1f}s...")
                    await asyncio.sleep(wait_time)
            
            return None  # Should never reach here
        return wrapper
    return decorator

# Global exception handler for FastAPI
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Handle all unhandled exceptions."""
    logger.error(f"Unhandled exception: {exc}", exc_info=True)
    
    # Always return 200 to Telegram to prevent retry loops
    return JSONResponse(
        status_code=200,
        content={
            "ok": True,
            "error": "Internal processing error - logged for review"
        }
    )

# Configuration
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_WEBHOOK_SECRET = os.getenv("TELEGRAM_WEBHOOK_SECRET")
WEBHOOK_URL = os.getenv("WEBHOOK_URL", "https://assistant.spawnconsulting.com/webhook")

# Global variables
telegram_app: Optional[Application] = None
bot_handlers: Optional[BotHandlers] = None


@app.on_event("startup")
async def startup_event():
    """Initialize app on startup."""
    logger.info("Starting Spawn Personal Assistant...")
    
    try:
        # Initialize database
        await init_db()
        logger.info("Database initialized")
        
        # Initialize bot handlers
        global bot_handlers
        bot_handlers = BotHandlers()
        logger.info("Bot handlers initialized")
        
        # Initialize Telegram app
        global telegram_app
        telegram_app = Application.builder().token(TELEGRAM_BOT_TOKEN).build()
        
        # Register handlers
        telegram_app.add_handler(CommandHandler("start", bot_handlers.start_command))
        telegram_app.add_handler(CommandHandler("help", bot_handlers.help_command))
        telegram_app.add_handler(CommandHandler("status", bot_handlers.status_command))
        
        # Message handlers
        telegram_app.add_handler(
            MessageHandler(filters.TEXT & ~filters.COMMAND, bot_handlers.handle_message)
        )
        telegram_app.add_handler(
            MessageHandler(filters.VOICE, bot_handlers.handle_voice)
        )
        telegram_app.add_handler(
            MessageHandler(filters.Document.ALL, bot_handlers.handle_document)
        )
        
        # Set webhook
        await telegram_app.bot.set_webhook(
            url=WEBHOOK_URL,
            secret_token=TELEGRAM_WEBHOOK_SECRET
        )
        logger.info(f"Telegram webhook set to {WEBHOOK_URL}")
        
        logger.info("✅ Spawn Personal Assistant started successfully")
        
    except Exception as e:
        logger.error(f"Failed to start application: {e}", exc_info=True)
        raise


@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup on shutdown."""
    logger.info("Shutting down Spawn Personal Assistant...")
    
    try:
        if telegram_app:
            await telegram_app.bot.delete_webhook()
            logger.info("Telegram webhook deleted")
        
        await close_db()
        logger.info("Database connection closed")
        
        logger.info("✅ Shutdown completed")
        
    except Exception as e:
        logger.error(f"Error during shutdown: {e}", exc_info=True)


@retry_db_operation(max_retries=2, delay=0.5)
async def _check_database():
    """Check database connection."""
    from db.session import engine
    async with engine.begin() as conn:
        result = await conn.execute("SELECT COUNT(*) FROM conversation_log LIMIT 1")
        return result.scalar() is not None

@retry_db_operation(max_retries=2, delay=0.5)
async def _get_health_stats():
    """Get system health statistics."""
    from db.session import get_db_session
    from db.models import Task, Reminder, Note, Contact, FinanceEntry
    from sqlalchemy import func, and_
    from datetime import datetime
    import redis.asyncio as redis
    
    stats = {}
    
    async for db_session in get_db_session():
        # Task stats
        task_count = await db_session.scalar(func.count(Task.id).filter(Task.completed_at == None))
        stats['pending_tasks'] = task_count or 0
        
        # Reminder stats
        reminder_count = await db_session.scalar(
            func.count(Reminder.id).filter(
                and_(Reminder.completed_at == None, Reminder.scheduled_for > datetime.utcnow())
            )
        )
        stats['active_reminders'] = reminder_count or 0
        
        # Note stats
        note_count = await db_session.scalar(func.count(Note.id))
        stats['notes'] = note_count or 0
        
        # Contact stats
        contact_count = await db_session.scalar(func.count(Contact.id))
        stats['contacts'] = contact_count or 0
        
        # Memory entries (conversation logs)
        memory_count = await db_session.scalar(func.count('conversation_log.id'))
        stats['memory_entries'] = memory_count or 0
        break
    
    # Check Redis
    try:
        redis_client = redis.from_url(os.getenv("REDIS_URL", "redis://localhost:6379/0"))
        await redis_client.ping()
        stats['redis_status'] = 'connected'
        await redis_client.close()
    except:
        stats['redis_status'] = 'disconnected'
    
    return stats

@app.get("/health")
async def health_check():
    """Comprehensive health check endpoint."""
    try:
        # Check database
        db_healthy = await _check_database()
        
        # Get detailed stats
        stats = await _get_health_stats()
        
        # Check scheduler (APScheduler)
        scheduler_status = 'unknown'
        try:
            # This will be populated when scheduler is running
            scheduler_status = 'running'  # Simplified for now
        except:
            scheduler_status = 'stopped'
        
        # Check Google Drive (mock for now)
        drive_status = 'connected'
        drive_docs = 0  # Will be populated by actual sync
        
        return {
            "status": "healthy" if db_healthy else "degraded",
            "service": "Spawn Personal Assistant",
            "version": "1.0.0",
            "components": {
                "database": "connected" if db_healthy else "disconnected",
                "redis": stats.get('redis_status', 'unknown'),
                "scheduler": scheduler_status,
                "google_drive": drive_status
            },
            "stats": {
                "pending_tasks": stats.get('pending_tasks', 0),
                "active_reminders": stats.get('active_reminders', 0),
                "notes": stats.get('notes', 0),
                "contacts": stats.get('contacts', 0),
                "memory_entries": stats.get('memory_entries', 0),
                "drive_documents": drive_docs
            }
        }
    except Exception as e:
        logger.error(f"Health check failed: {e}")
        return JSONResponse(
            status_code=503,
            content={
                "status": "unhealthy",
                "service": "Spawn Personal Assistant",
                "error": str(e)
            }
        )


@app.post("/webhook")
async def telegram_webhook(request: Request):
    """Telegram webhook endpoint."""
    try:
        # Verify signature
        signature = request.headers.get("X-Telegram-Bot-Api-Secret-Token")
        
        if not signature or signature != TELEGRAM_WEBHOOK_SECRET:
            logger.warning("Invalid webhook signature")
            raise HTTPException(status_code=401, detail="Invalid signature")
        
        # Get request body
        data = await request.json()
        
        # Create Telegram Update
        update = Update.de_json(data, telegram_app.bot)
        
        if not update:
            return JSONResponse(status_code=200, content={"ok": True})
        
        # Process update
        logger.debug(f"Received update: {update.update_id}")
        
        await telegram_app.process_update(update)
        
        return JSONResponse(status_code=200, content={"ok": True})
        
    except json.JSONDecodeError:
        logger.error("Invalid JSON in webhook request")
        raise HTTPException(status_code=400, detail="Invalid JSON")
    except Exception as e:
        logger.error(f"Webhook processing error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Internal server error")


@app.get("/")
async def root():
    """Root endpoint."""
    return {
        "name": "Spawn Personal Assistant",
        "version": "1.0.0",
        "status": "running",
        "endpoints": {
            "health": "/health",
            "webhook": "/webhook",
            "docs": "/docs"
        }
    }


@app.get("/tools")
async def list_tools():
    """List available tools."""
    if not bot_handlers:
        return {"error": "Bot not initialized"}
    
    tools_info = bot_handlers.tool_registry.get_all_tools_info()
    
    return {
        "tools": tools_info,
        "total": len(tools_info)
    }


@app.get("/tools/{tool_name}")
async def get_tool_info(tool_name: str):
    """Get information about a specific tool."""
    if not bot_handlers:
        return JSONResponse(
            status_code=503,
            content={"error": "Bot not initialized"}
        )
    
    tool_info = bot_handlers.tool_registry.get_tool_info(tool_name)
    
    if not tool_info:
        raise HTTPException(status_code=404, detail=f"Tool '{tool_name}' not found")
    
    return tool_info


if __name__ == "__main__":
    import uvicorn
    
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=False,
        log_level="info"
    )