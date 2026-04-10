from typing import Dict, Any, List, Optional
from datetime import datetime
import re

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, or_
import dateparser

from .base import BaseTool, ToolResult, UserContext
from .registry import register_tool
from db.models import Task


@register_tool
class CreateTaskTool(BaseTool):
    """Tool to create a new task."""
    
    @property
    def name(self) -> str:
        return "create_task"
    
    @property
    def description(self) -> str:
        return "Create a new task with title, description, priority, and due date"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "title": {"type": "string", "description": "Task title"},
            "description": {"type": "string", "description": "Task description", "required": False},
            "priority": {"type": "integer", "description": "Priority 1-5 (1=critical, 2=important, 3=normal)", "required": False},
            "project": {"type": "string", "description": "Project name", "required": False},
            "due_date": {"type": "string", "description": "Due date (natural language or ISO format)", "required": False},
            "source": {"type": "string", "description": "Source of task creation", "required": False}
        }
    
    @property
    def required_parameters(self) -> List[str]:
        return ["title"]
    
    def _parse_priority(self, text: str) -> int:
        """Parse natural language priority."""
        text_lower = text.lower()
        if any(word in text_lower for word in ["urgent", "critical", "asap", "emergency"]):
            return 1
        elif any(word in text_lower for word in ["important", "high"]):
            return 2
        elif any(word in text_lower for word in ["low", "whenever", "someday"]):
            return 4
        elif any(word in text_lower for word in ["minimal", "nice to have"]):
            return 5
        return 3  # Normal priority
    
    def _detect_project(self, text: str) -> Optional[str]:
        """Auto-detect project from text."""
        text_lower = text.lower()
        projects = ["spawn", "wafian", "baristika", "cch", "herald", "checkit", "personal", "finance", "legal"]
        
        for project in projects:
            if project in text_lower:
                return project
        return None
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        title = parameters["title"]
        description = parameters.get("description", "")
        full_text = f"{title} {description}".strip()
        
        # Parse priority from text if not explicitly provided
        priority = parameters.get("priority")
        if priority is None:
            priority = self._parse_priority(full_text)
        
        # Auto-detect project if not provided
        project = parameters.get("project")
        if project is None:
            project = self._detect_project(full_text)
        
        # Parse due date
        due_date = None
        if due_date_str := parameters.get("due_date"):
            try:
                # Try ISO format first
                due_date = datetime.fromisoformat(due_date_str.replace('Z', '+00:00'))
            except ValueError:
                # Try natural language parsing
                due_date = dateparser.parse(
                    due_date_str,
                    settings={'TIMEZONE': 'Europe/Belgrade', 'RETURN_AS_TIMEZONE_AWARE': True}
                )
                if not due_date:
                    return ToolResult.error(f"Could not parse due date: {due_date_str}")
        
        task = Task(
            user_id=context.user_id,
            title=title,
            description=description,
            priority=priority,
            project=project,
            due_date=due_date,
            source=parameters.get("source", "text"),
            raw_input=str(parameters)
        )
        
        db_session.add(task)
        await db_session.commit()
        
        # Format response with details
        details = []
        if priority and priority <= 2:
            priority_name = "Critical" if priority == 1 else "Important"
            details.append(f"Priority: {priority_name}")
        if project:
            details.append(f"Project: {project}")
        if due_date:
            details.append(f"Due: {due_date.strftime('%b %d at %H:%M')}")
        
        message = f"Created task: {task.title}"
        if details:
            message += f" ({', '.join(details)})"
        
        return ToolResult.success(
            message,
            data={"task_id": str(task.id), "title": task.title, "priority": priority, "project": project}
        )


@register_tool
class ListTasksTool(BaseTool):
    """Tool to list tasks with filtering options."""
    
    @property
    def name(self) -> str:
        return "list_tasks"
    
    @property
    def description(self) -> str:
        return "List tasks with optional filtering by status, category, or project"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "status": {"type": "string", "description": "Filter by status (pending/completed)", "required": False},
            "project": {"type": "string", "description": "Filter by project", "required": False},
            "limit": {"type": "integer", "description": "Maximum number of tasks", "required": False}
        }
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        query = select(Task).where(Task.user_id == context.user_id)
        
        # Default to pending tasks unless specified
        status = parameters.get("status", "pending")
        query = query.where(Task.status == status)
        
        if project := parameters.get("project"):
            query = query.where(Task.project == project)
        
        # Sort by priority first, then due date, then creation date
        query = query.order_by(
            Task.priority.asc(),
            Task.due_date.asc().nullslast(),
            Task.created_at.desc()
        )
        
        if limit := parameters.get("limit", 20):
            query = query.limit(limit)
        
        result = await db_session.execute(query)
        tasks = result.scalars().all()
        
        task_list = []
        for task in tasks:
            task_data = {
                "id": str(task.id),
                "title": task.title,
                "description": task.description,
                "status": task.status,
                "priority": task.priority,
                "project": task.project,
                "created_at": task.created_at.isoformat() if task.created_at else None,
                "due_date": task.due_date.isoformat() if task.due_date else None
            }
            task_list.append(task_data)
        
        return ToolResult.success(
            f"Found {len(tasks)} tasks",
            data={"tasks": task_list, "count": len(tasks)}
        )


@register_tool
class CompleteTaskTool(BaseTool):
    """Tool to mark a task as completed."""
    
    @property
    def name(self) -> str:
        return "complete_task"
    
    @property
    def description(self) -> str:
        return "Mark a task as completed"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "task_id": {"type": "string", "description": "Task ID to complete"}
        }
    
    @property
    def required_parameters(self) -> List[str]:
        return ["task_id"]
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        task_id = parameters["task_id"]
        
        query = select(Task).where(
            and_(Task.id == task_id, Task.user_id == context.user_id)
        )
        result = await db_session.execute(query)
        task = result.scalar_one_or_none()
        
        if not task:
            return ToolResult.error("Task not found")
        
        task.status = "completed"
        task.completed_at = datetime.utcnow()
        
        await db_session.commit()
        
        return ToolResult.success(
            f"Completed task: {task.title}",
            data={"task_id": str(task.id), "title": task.title}
        )


@register_tool
class UpdateTaskTool(BaseTool):
    """Tool to update a task."""
    
    @property
    def name(self) -> str:
        return "update_task"
    
    @property
    def description(self) -> str:
        return "Update a task's properties"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "task_id": {"type": "string", "description": "Task ID to update"},
            "title": {"type": "string", "description": "New title", "required": False},
            "description": {"type": "string", "description": "New description", "required": False},
            "priority": {"type": "integer", "description": "New priority 1-5", "required": False},
            "project": {"type": "string", "description": "New project", "required": False},
            "due_date": {"type": "string", "description": "New due date", "required": False},
            "status": {"type": "string", "description": "New status", "required": False}
        }
    
    @property
    def required_parameters(self) -> List[str]:
        return ["task_id"]
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        task_id = parameters["task_id"]
        
        query = select(Task).where(
            and_(Task.id == task_id, Task.user_id == context.user_id)
        )
        result = await db_session.execute(query)
        task = result.scalar_one_or_none()
        
        if not task:
            return ToolResult.error("Task not found")
        
        # Update fields if provided
        updated_fields = []
        
        if "title" in parameters:
            task.title = parameters["title"]
            updated_fields.append("title")
        
        if "description" in parameters:
            task.description = parameters["description"]
            updated_fields.append("description")
        
        if "priority" in parameters:
            task.priority = parameters["priority"]
            updated_fields.append("priority")
        
        if "project" in parameters:
            task.project = parameters["project"]
            updated_fields.append("project")
        
        if "status" in parameters:
            task.status = parameters["status"]
            if parameters["status"] == "completed":
                task.completed_at = datetime.utcnow()
            updated_fields.append("status")
        
        if "due_date" in parameters:
            due_date_str = parameters["due_date"]
            try:
                task.due_date = datetime.fromisoformat(due_date_str.replace('Z', '+00:00'))
            except ValueError:
                # Try natural language parsing
                due_date = dateparser.parse(
                    due_date_str,
                    settings={'TIMEZONE': 'Europe/Belgrade', 'RETURN_AS_TIMEZONE_AWARE': True}
                )
                if not due_date:
                    return ToolResult.error(f"Could not parse due date: {due_date_str}")
                task.due_date = due_date
            updated_fields.append("due_date")
        
        await db_session.commit()
        
        return ToolResult.success(
            f"Updated task: {task.title} ({', '.join(updated_fields)})",
            data={"task_id": str(task.id), "title": task.title, "updated_fields": updated_fields}
        )


@register_tool
class DeleteTaskTool(BaseTool):
    """Tool to delete a task."""
    
    @property
    def name(self) -> str:
        return "delete_task"
    
    @property
    def description(self) -> str:
        return "Delete a task permanently"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "task_id": {"type": "string", "description": "Task ID to delete"}
        }
    
    @property
    def required_parameters(self) -> List[str]:
        return ["task_id"]
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        task_id = parameters["task_id"]
        
        query = select(Task).where(
            and_(Task.id == task_id, Task.user_id == context.user_id)
        )
        result = await db_session.execute(query)
        task = result.scalar_one_or_none()
        
        if not task:
            return ToolResult.error("Task not found")
        
        task_title = task.title
        await db_session.delete(task)
        await db_session.commit()
        
        return ToolResult.success(
            f"Deleted task: {task_title}",
            data={"task_id": task_id, "title": task_title}
        )