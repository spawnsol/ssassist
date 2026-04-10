from typing import Dict, Any, List, Optional
from decimal import Decimal
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, or_, func
from datetime import datetime

from .base import BaseTool, ToolResult, UserContext
from .registry import register_tool
from db.models import MemoryProfile, ConversationLog
from memory.profile import MemoryProfile as MemoryProfileService


@register_tool
class SaveMemoryTool(BaseTool):
    """Tool to save information to user's memory profile."""
    
    @property
    def name(self) -> str:
        return "save_memory"
    
    @property
    def description(self) -> str:
        return "Save important information about the user to memory profile"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "key": {"type": "string", "description": "Memory key/identifier"},
            "value": {"type": "string", "description": "Memory value/content"},
            "category": {"type": "string", "description": "Memory category", "required": False},
            "confidence": {"type": "number", "description": "Confidence level 0.0-1.0", "required": False},
            "source": {"type": "string", "description": "Source of information", "required": False}
        }
    
    @property
    def required_parameters(self) -> List[str]:
        return ["key", "value"]
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        # Check if memory already exists
        query = select(MemoryProfile).where(
            and_(
                MemoryProfile.user_id == context.user_id,
                MemoryProfile.key == parameters["key"]
            )
        )
        result = await db_session.execute(query)
        memory = result.scalar_one_or_none()
        
        confidence = parameters.get("confidence", 1.0)
        if confidence < 0.0 or confidence > 1.0:
            return ToolResult.error("Confidence must be between 0.0 and 1.0")
        
        if memory:
            # Update existing memory
            memory.value = parameters["value"]
            memory.category = parameters.get("category", memory.category)
            memory.confidence = Decimal(str(confidence))
            memory.source = parameters.get("source", memory.source)
            memory.last_updated = datetime.utcnow()
            action = "updated"
        else:
            # Create new memory
            memory = MemoryProfile(
                user_id=context.user_id,
                key=parameters["key"],
                value=parameters["value"],
                category=parameters.get("category"),
                confidence=Decimal(str(confidence)),
                source=parameters.get("source", "conversation")
            )
            db_session.add(memory)
            action = "saved"
        
        await db_session.commit()
        
        return ToolResult.success(
            f"Memory {action}: {memory.key}",
            data={
                "memory_id": str(memory.id),
                "key": memory.key,
                "value": memory.value,
                "category": memory.category,
                "confidence": str(memory.confidence)
            }
        )


@register_tool
class GetMemoryTool(BaseTool):
    """Tool to retrieve information from user's memory profile."""
    
    @property
    def name(self) -> str:
        return "get_memory"
    
    @property
    def description(self) -> str:
        return "Retrieve information from user's memory profile"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "key": {"type": "string", "description": "Memory key to retrieve", "required": False},
            "category": {"type": "string", "description": "Memory category to search", "required": False},
            "query": {"type": "string", "description": "Search query in keys/values", "required": False}
        }
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        query = select(MemoryProfile).where(MemoryProfile.user_id == context.user_id)
        
        if key := parameters.get("key"):
            query = query.where(MemoryProfile.key == key)
        
        if category := parameters.get("category"):
            query = query.where(MemoryProfile.category == category)
        
        if search_query := parameters.get("query"):
            query = query.where(
                or_(
                    MemoryProfile.key.ilike(f"%{search_query}%"),
                    MemoryProfile.value.ilike(f"%{search_query}%")
                )
            )
        
        query = query.order_by(MemoryProfile.last_updated.desc())
        
        result = await db_session.execute(query)
        memories = result.scalars().all()
        
        if not memories:
            return ToolResult.success(
                "No memories found matching criteria",
                data={"memories": [], "count": 0}
            )
        
        memory_list = []
        for memory in memories:
            memory_data = {
                "id": str(memory.id),
                "key": memory.key,
                "value": memory.value,
                "category": memory.category,
                "confidence": str(memory.confidence),
                "last_updated": memory.last_updated.isoformat() if memory.last_updated else None,
                "source": memory.source
            }
            memory_list.append(memory_data)
        
        return ToolResult.success(
            f"Found {len(memories)} memories",
            data={"memories": memory_list, "count": len(memories)}
        )


@register_tool
class LogConversationTool(BaseTool):
    """Tool to log conversation messages."""
    
    @property
    def name(self) -> str:
        return "log_conversation"
    
    @property
    def description(self) -> str:
        return "Log a conversation message"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "role": {"type": "string", "description": "Message role (user, assistant, system)"},
            "content": {"type": "string", "description": "Message content"},
            "message_type": {"type": "string", "description": "Message type", "required": False},
            "session_id": {"type": "string", "description": "Session identifier", "required": False}
        }
    
    @property
    def required_parameters(self) -> List[str]:
        return ["role", "content"]
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        log_entry = ConversationLog(
            user_id=context.user_id,
            role=parameters["role"],
            content=parameters["content"],
            message_type=parameters.get("message_type", "text"),
            session_id=context.session_id
        )
        
        db_session.add(log_entry)
        await db_session.commit()
        
        return ToolResult.success(
            "Conversation logged",
            data={
                "log_id": str(log_entry.id),
                "role": log_entry.role,
                "timestamp": log_entry.timestamp.isoformat()
            }
        )


@register_tool
class GetConversationHistoryTool(BaseTool):
    """Tool to get recent conversation history."""
    
    @property
    def name(self) -> str:
        return "get_conversation_history"
    
    @property
    def description(self) -> str:
        return "Get recent conversation history"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "limit": {"type": "integer", "description": "Maximum number of messages", "required": False},
            "session_id": {"type": "string", "description": "Filter by session", "required": False},
            "role": {"type": "string", "description": "Filter by role", "required": False}
        }
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        query = select(ConversationLog).where(ConversationLog.user_id == context.user_id)
        
        if session_id := parameters.get("session_id"):
            query = query.where(ConversationLog.session_id == session_id)
        
        if role := parameters.get("role"):
            query = query.where(ConversationLog.role == role)
        
        query = query.order_by(ConversationLog.timestamp.desc())
        
        if limit := parameters.get("limit", 50):
            query = query.limit(limit)
        
        result = await db_session.execute(query)
        logs = result.scalars().all()
        
        # Reverse to get chronological order
        logs = list(reversed(logs))
        
        conversation_list = []
        for log in logs:
            log_data = {
                "id": str(log.id),
                "role": log.role,
                "content": log.content[:500] + "..." if len(log.content) > 500 else log.content,
                "message_type": log.message_type,
                "timestamp": log.timestamp.isoformat(),
                "session_id": str(log.session_id) if log.session_id else None
            }
            conversation_list.append(log_data)
        
        return ToolResult.success(
            f"Found {len(conversation_list)} messages",
            data={"messages": conversation_list, "count": len(conversation_list)}
        )


@register_tool
class GetGoalsTool(BaseTool):
    """Tool to get user's goals from memory."""
    
    @property
    def name(self) -> str:
        return "get_goals"
    
    @property
    def description(self) -> str:
        return "Get user's goals from memory profile"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {}
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        memory_service = MemoryProfileService()
        goals = await memory_service.get_category(context.user_id, "goals", db_session)
        
        return ToolResult.success(
            f"Found {len(goals)} goals",
            data={"goals": goals}
        )


@register_tool
class UpdateGoalTool(BaseTool):
    """Tool to update a user goal."""
    
    @property
    def name(self) -> str:
        return "update_goal"
    
    @property
    def description(self) -> str:
        return "Update or add a user goal"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "key": {"type": "string", "description": "Goal key/identifier"},
            "value": {"type": "string", "description": "Goal description/value"}
        }
    
    @property
    def required_parameters(self) -> List[str]:
        return ["key", "value"]
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        memory_service = MemoryProfileService()
        await memory_service.upsert(
            user_id=context.user_id,
            key=parameters["key"],
            value=parameters["value"],
            session=db_session,
            category="goals",
            confidence=1.0,
            source="goal_update"
        )
        
        return ToolResult.success(
            f"Goal updated: {parameters['key']}",
            data={"key": parameters["key"], "value": parameters["value"]}
        )


@register_tool
class GetProfileSummaryTool(BaseTool):
    """Tool to get formatted user profile summary."""
    
    @property
    def name(self) -> str:
        return "get_profile_summary"
    
    @property
    def description(self) -> str:
        return "Get formatted user profile summary"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {}
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        memory_service = MemoryProfileService()
        context_string = await memory_service.get_context_string(context.user_id, db_session)
        
        return ToolResult.success(
            "Profile summary retrieved",
            data={"profile_summary": context_string}
        )


@register_tool
class RememberTool(BaseTool):
    """Tool to explicitly remember information."""
    
    @property
    def name(self) -> str:
        return "remember"
    
    @property
    def description(self) -> str:
        return "Explicitly remember information with key, value, and category"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "key": {"type": "string", "description": "Memory key"},
            "value": {"type": "string", "description": "Value to remember"},
            "category": {"type": "string", "description": "Memory category", "required": False}
        }
    
    @property
    def required_parameters(self) -> List[str]:
        return ["key", "value"]
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        memory_service = MemoryProfileService()
        await memory_service.upsert(
            user_id=context.user_id,
            key=parameters["key"],
            value=parameters["value"],
            session=db_session,
            category=parameters.get("category", "context"),
            confidence=1.0,
            source="explicit"
        )
        
        return ToolResult.success(
            f"Remembered: {parameters['key']}",
            data={"key": parameters["key"], "value": parameters["value"], "category": parameters.get("category", "context")}
        )


@register_tool
class ForgetTool(BaseTool):
    """Tool to forget/delete memory entries."""
    
    @property
    def name(self) -> str:
        return "forget"
    
    @property
    def description(self) -> str:
        return "Delete a memory entry by key"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "key": {"type": "string", "description": "Memory key to delete"}
        }
    
    @property
    def required_parameters(self) -> List[str]:
        return ["key"]
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        memory_service = MemoryProfileService()
        deleted = await memory_service.delete(context.user_id, parameters["key"], db_session)
        
        if deleted:
            return ToolResult.success(f"Forgot: {parameters['key']}")
        else:
            return ToolResult.error(f"Memory key not found: {parameters['key']}")