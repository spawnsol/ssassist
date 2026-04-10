from typing import Dict, Any, List
from datetime import datetime
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_

from .base import BaseTool, ToolResult, UserContext
from .registry import register_tool
from db.models import MarketResearch
from scheduler.market_intel import MarketIntelligence


@register_tool
class MarketResearchTool(BaseTool):
    """Tool to perform market research."""
    
    def __init__(self):
        super().__init__()
        self.market_intel = MarketIntelligence()
    
    @property
    def name(self) -> str:
        return "market_research"
    
    @property
    def description(self) -> str:
        return "Perform market research on a topic and return immediate results"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "topic": {"type": "string", "description": "Research topic"},
            "depth": {"type": "string", "description": "Research depth (quick, standard)", "required": False},
            "tags": {"type": "array", "description": "Topic tags", "required": False}
        }
    
    @property
    def required_parameters(self) -> List[str]:
        return ["topic"]
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        try:
            topic = parameters["topic"]
            depth = parameters.get("depth", "quick")
            
            # Run research immediately
            report = await self.market_intel.run_research(
                topic=topic,
                depth=depth,
                user_id=context.user_id,
                db_session=db_session
            )
            
            return ToolResult.success(
                f"Research completed for: {topic}",
                data={
                    "topic": topic,
                    "depth": depth,
                    "report": report
                },
                display_content=report
            )
            
        except Exception as e:
            return ToolResult.error(f"Research failed: {str(e)}")


@register_tool
class CreateResearchRequestTool(BaseTool):
    """Tool to create a market research request (legacy - for compatibility)."""
    
    @property
    def name(self) -> str:
        return "create_research_request"
    
    @property
    def description(self) -> str:
        return "Create a market research request for a topic"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "topic": {"type": "string", "description": "Research topic"},
            "depth": {"type": "string", "description": "Research depth (quick, detailed, comprehensive)", "required": False},
            "tags": {"type": "array", "description": "Topic tags", "required": False}
        }
    
    @property
    def required_parameters(self) -> List[str]:
        return ["topic"]
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        research = MarketResearch(
            user_id=context.user_id,
            topic=parameters["topic"],
            depth=parameters.get("depth", "quick"),
            tags=parameters.get("tags", [])
        )
        
        db_session.add(research)
        await db_session.commit()
        
        return ToolResult.success(
            f"Created research request: {research.topic}",
            data={
                "research_id": str(research.id),
                "topic": research.topic,
                "depth": research.depth
            },
            requires_followup=True,
            followup_message="Research request created. I'll gather information and provide a summary soon."
        )


@register_tool
class GetResearchTool(BaseTool):
    """Tool to get research results."""
    
    @property
    def name(self) -> str:
        return "get_research"
    
    @property
    def description(self) -> str:
        return "Get research results by ID or topic"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "research_id": {"type": "string", "description": "Research ID", "required": False},
            "topic": {"type": "string", "description": "Research topic", "required": False}
        }
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        query = select(MarketResearch).where(MarketResearch.user_id == context.user_id)
        
        if research_id := parameters.get("research_id"):
            query = query.where(MarketResearch.id == research_id)
        elif topic := parameters.get("topic"):
            query = query.where(MarketResearch.topic.ilike(f"%{topic}%"))
        else:
            return ToolResult.error("Either research_id or topic must be provided")
        
        query = query.order_by(MarketResearch.requested_at.desc())
        
        result = await db_session.execute(query)
        research_list = result.scalars().all()
        
        if not research_list:
            return ToolResult.error("No research found")
        
        research_data = []
        for research in research_list:
            data = {
                "id": str(research.id),
                "topic": research.topic,
                "summary": research.summary,
                "sources": research.sources,
                "tags": research.tags or [],
                "depth": research.depth,
                "requested_at": research.requested_at.isoformat() if research.requested_at else None,
                "completed_at": research.completed_at.isoformat() if research.completed_at else None,
                "status": "completed" if research.completed_at else "pending"
            }
            research_data.append(data)
        
        return ToolResult.success(
            f"Found {len(research_data)} research items",
            data={"research": research_data, "count": len(research_data)}
        )


@register_tool
class ListResearchTool(BaseTool):
    """Tool to list recent research requests."""
    
    @property
    def name(self) -> str:
        return "list_research"
    
    @property
    def description(self) -> str:
        return "List recent research requests"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "status": {"type": "string", "description": "Filter by status (pending, completed)", "required": False},
            "depth": {"type": "string", "description": "Filter by depth", "required": False},
            "limit": {"type": "integer", "description": "Maximum number of items", "required": False}
        }
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        query = select(MarketResearch).where(MarketResearch.user_id == context.user_id)
        
        # Filter by status
        if status := parameters.get("status"):
            if status == "completed":
                query = query.where(MarketResearch.completed_at.isnot(None))
            elif status == "pending":
                query = query.where(MarketResearch.completed_at.is_(None))
        
        # Filter by depth
        if depth := parameters.get("depth"):
            query = query.where(MarketResearch.depth == depth)
        
        query = query.order_by(MarketResearch.requested_at.desc())
        
        if limit := parameters.get("limit", 10):
            query = query.limit(limit)
        
        result = await db_session.execute(query)
        research_list = result.scalars().all()
        
        research_data = []
        for research in research_list:
            data = {
                "id": str(research.id),
                "topic": research.topic,
                "depth": research.depth,
                "tags": research.tags or [],
                "requested_at": research.requested_at.isoformat() if research.requested_at else None,
                "completed_at": research.completed_at.isoformat() if research.completed_at else None,
                "status": "completed" if research.completed_at else "pending",
                "has_summary": bool(research.summary)
            }
            research_data.append(data)
        
        return ToolResult.success(
            f"Found {len(research_data)} research items",
            data={"research": research_data, "count": len(research_data)}
        )