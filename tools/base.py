from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, List
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession


@dataclass
class UserContext:
    """Context about the user for tool execution."""
    user_id: int
    session_id: Optional[UUID] = None
    language: str = "en"
    timezone: str = "UTC"
    preferences: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ToolResult:
    """Result returned by a tool execution."""
    success: bool
    message: str
    data: Optional[Dict[str, Any]] = None
    requires_followup: bool = False
    followup_message: Optional[str] = None
    
    @classmethod
    def success(
        cls,
        message: str,
        data: Optional[Dict[str, Any]] = None,
        requires_followup: bool = False,
        followup_message: Optional[str] = None
    ) -> "ToolResult":
        """Create a successful tool result."""
        return cls(
            success=True,
            message=message,
            data=data,
            requires_followup=requires_followup,
            followup_message=followup_message
        )
    
    @classmethod
    def error(cls, message: str, data: Optional[Dict[str, Any]] = None) -> "ToolResult":
        """Create an error tool result."""
        return cls(
            success=False,
            message=message,
            data=data
        )


class BaseTool(ABC):
    """Base class for all assistant tools."""
    
    @property
    @abstractmethod
    def name(self) -> str:
        """Tool name identifier."""
        pass
    
    @property
    @abstractmethod
    def description(self) -> str:
        """Human-readable description of what the tool does."""
        pass
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        """Parameter schema for the tool. Override if parameters are needed."""
        return {}
    
    @property
    def required_parameters(self) -> List[str]:
        """List of required parameter names. Override if parameters are needed."""
        return []
    
    @abstractmethod
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        """Execute the tool with given parameters and context."""
        pass
    
    def validate_parameters(self, parameters: Dict[str, Any]) -> None:
        """Validate parameters before execution. Override for custom validation."""
        for param in self.required_parameters:
            if param not in parameters:
                raise ValueError(f"Missing required parameter: {param}")
    
    async def __call__(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        """Execute the tool with parameter validation."""
        try:
            self.validate_parameters(parameters)
            return await self.execute(parameters, context, db_session)
        except ValueError as e:
            return ToolResult.error(str(e))
        except Exception as e:
            return ToolResult.error(f"Tool execution failed: {str(e)}")