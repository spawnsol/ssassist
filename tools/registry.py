from typing import Dict, Optional, Type, Any, List
import logging

from .base import BaseTool, ToolResult, UserContext
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class ToolRegistry:
    """Registry for managing assistant tools."""
    
    def __init__(self):
        self._tools: Dict[str, BaseTool] = {}
    
    def register(self, tool: BaseTool) -> None:
        """Register a tool."""
        self._tools[tool.name] = tool
        logger.info(f"Registered tool: {tool.name}")
    
    def unregister(self, tool_name: str) -> None:
        """Unregister a tool."""
        if tool_name in self._tools:
            del self._tools[tool_name]
            logger.info(f"Unregistered tool: {tool_name}")
    
    def get_tool(self, name: str) -> Optional[BaseTool]:
        """Get a tool by name."""
        return self._tools.get(name)
    
    def list_tools(self) -> List[str]:
        """List all registered tool names."""
        return list(self._tools.keys())
    
    def get_tool_info(self, name: str) -> Optional[Dict[str, Any]]:
        """Get information about a tool."""
        tool = self._tools.get(name)
        if not tool:
            return None
        
        return {
            "name": tool.name,
            "description": tool.description,
            "parameters": tool.parameters,
            "required_parameters": tool.required_parameters
        }
    
    def get_all_tools_info(self) -> Dict[str, Dict[str, Any]]:
        """Get information about all registered tools."""
        return {name: self.get_tool_info(name) for name in self._tools.keys()}
    
    async def execute_tool(
        self,
        tool_name: str,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        """Execute a tool by name."""
        tool = self._tools.get(tool_name)
        if not tool:
            return ToolResult.error(f"Unknown tool: {tool_name}")
        
        try:
            return await tool(parameters, context, db_session)
        except Exception as e:
            logger.error(f"Error executing tool {tool_name}: {e}", exc_info=True)
            return ToolResult.error(f"Tool execution failed: {str(e)}")


# Global tool registry instance
tool_registry = ToolRegistry()


def register_tool(tool_class: Type[BaseTool]) -> Type[BaseTool]:
    """Decorator to register a tool class."""
    tool_instance = tool_class()
    tool_registry.register(tool_instance)
    return tool_class