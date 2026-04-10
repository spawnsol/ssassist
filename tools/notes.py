from typing import Dict, Any, List, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, or_, func

from .base import BaseTool, ToolResult, UserContext
from .registry import register_tool
from db.models import Note


@register_tool
class CreateNoteTool(BaseTool):
    """Tool to create a new note."""
    
    @property
    def name(self) -> str:
        return "create_note"
    
    @property
    def description(self) -> str:
        return "Create a new note with content and optional tags"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "content": {"type": "string", "description": "Note content"},
            "tags": {"type": "array", "description": "Note tags", "required": False},
            "project": {"type": "string", "description": "Project name", "required": False},
            "source": {"type": "string", "description": "Note source", "required": False}
        }
    
    @property
    def required_parameters(self) -> List[str]:
        return ["content"]
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        note = Note(
            user_id=context.user_id,
            content=parameters["content"],
            tags=parameters.get("tags", []),
            project=parameters.get("project"),
            source=parameters.get("source", "telegram")
        )
        
        db_session.add(note)
        await db_session.commit()
        
        return ToolResult.success(
            f"Created note: {note.content[:50]}...",
            data={
                "note_id": str(note.id),
                "content": note.content,
                "tags": note.tags
            }
        )


@register_tool
class SearchNotesTool(BaseTool):
    """Tool to search notes by content or tags."""
    
    @property
    def name(self) -> str:
        return "search_notes"
    
    @property
    def description(self) -> str:
        return "Search notes by content, tags, or project"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "query": {"type": "string", "description": "Search query", "required": False},
            "tags": {"type": "array", "description": "Filter by tags", "required": False},
            "project": {"type": "string", "description": "Filter by project", "required": False},
            "limit": {"type": "integer", "description": "Maximum number of notes", "required": False}
        }
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        query = select(Note).where(Note.user_id == context.user_id)
        
        # Search in content
        if search_query := parameters.get("query"):
            query = query.where(Note.content.ilike(f"%{search_query}%"))
        
        # Filter by tags
        if tags := parameters.get("tags"):
            query = query.where(Note.tags.overlap(tags))
        
        # Filter by project
        if project := parameters.get("project"):
            query = query.where(Note.project == project)
        
        query = query.order_by(Note.created_at.desc())
        
        if limit := parameters.get("limit", 20):
            query = query.limit(limit)
        
        result = await db_session.execute(query)
        notes = result.scalars().all()
        
        note_list = []
        for note in notes:
            note_data = {
                "id": str(note.id),
                "content": note.content[:200] + "..." if len(note.content) > 200 else note.content,
                "tags": note.tags or [],
                "project": note.project,
                "created_at": note.created_at.isoformat() if note.created_at else None
            }
            note_list.append(note_data)
        
        return ToolResult.success(
            f"Found {len(notes)} notes",
            data={"notes": note_list, "count": len(notes)}
        )


@register_tool
class GetNoteTool(BaseTool):
    """Tool to get a specific note by ID."""
    
    @property
    def name(self) -> str:
        return "get_note"
    
    @property
    def description(self) -> str:
        return "Get a specific note by ID"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "note_id": {"type": "string", "description": "Note ID"}
        }
    
    @property
    def required_parameters(self) -> List[str]:
        return ["note_id"]
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        note_id = parameters["note_id"]
        
        query = select(Note).where(
            and_(Note.id == note_id, Note.user_id == context.user_id)
        )
        result = await db_session.execute(query)
        note = result.scalar_one_or_none()
        
        if not note:
            return ToolResult.error("Note not found")
        
        note_data = {
            "id": str(note.id),
            "content": note.content,
            "tags": note.tags or [],
            "project": note.project,
            "source": note.source,
            "audio_s3_key": note.audio_s3_key,
            "created_at": note.created_at.isoformat() if note.created_at else None
        }
        
        return ToolResult.success(
            "Note retrieved",
            data={"note": note_data}
        )


@register_tool
class UpdateNoteTool(BaseTool):
    """Tool to update a note."""
    
    @property
    def name(self) -> str:
        return "update_note"
    
    @property
    def description(self) -> str:
        return "Update a note's content or tags"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "note_id": {"type": "string", "description": "Note ID"},
            "content": {"type": "string", "description": "New content", "required": False},
            "tags": {"type": "array", "description": "New tags", "required": False},
            "project": {"type": "string", "description": "New project", "required": False}
        }
    
    @property
    def required_parameters(self) -> List[str]:
        return ["note_id"]
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        note_id = parameters["note_id"]
        
        query = select(Note).where(
            and_(Note.id == note_id, Note.user_id == context.user_id)
        )
        result = await db_session.execute(query)
        note = result.scalar_one_or_none()
        
        if not note:
            return ToolResult.error("Note not found")
        
        # Update fields if provided
        if "content" in parameters:
            note.content = parameters["content"]
        
        if "tags" in parameters:
            note.tags = parameters["tags"]
        
        if "project" in parameters:
            note.project = parameters["project"]
        
        await db_session.commit()
        
        return ToolResult.success(
            "Note updated",
            data={
                "note_id": str(note.id),
                "content": note.content[:50] + "..." if len(note.content) > 50 else note.content
            }
        )


@register_tool
class DeleteNoteTool(BaseTool):
    """Tool to delete a note."""
    
    @property
    def name(self) -> str:
        return "delete_note"
    
    @property
    def description(self) -> str:
        return "Delete a note permanently"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "note_id": {"type": "string", "description": "Note ID to delete"}
        }
    
    @property
    def required_parameters(self) -> List[str]:
        return ["note_id"]
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        note_id = parameters["note_id"]
        
        query = select(Note).where(
            and_(Note.id == note_id, Note.user_id == context.user_id)
        )
        result = await db_session.execute(query)
        note = result.scalar_one_or_none()
        
        if not note:
            return ToolResult.error("Note not found")
        
        note_preview = note.content[:50] + "..." if len(note.content) > 50 else note.content
        await db_session.delete(note)
        await db_session.commit()
        
        return ToolResult.success(
            f"Deleted note: {note_preview}",
            data={"note_id": note_id, "content": note_preview}
        )