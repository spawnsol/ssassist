import os
import json
import logging
from datetime import date, datetime
from typing import List, Dict, Any, Optional

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_

from db.session import get_db_session
from db.models import MarketResearch

logger = logging.getLogger(__name__)


class MarketIntelligence:
    """Market intelligence collection and analysis."""
    
    def __init__(self):
        self.brave_api_key = os.getenv("BRAVE_SEARCH_API_KEY")
    
    async def get_digest(self) -> str:
        """Get formatted market digest with recent news."""
        try:
            today = date.today()
            date_str = today.strftime("%B %d")
            
            lines = [f"📰 MARKET PULSE — {date_str}"]
            
            # Define search queries and their sections
            search_queries = [
                ("hospitality technology POS venue management 2026", "🏨 HOSPITALITY & HORECA"),
                ("event ticketing technology 2026", "🎪 LIVE EVENTS & TICKETING"),
                ("enterprise AI LLM 2026", "🤖 AI & SOFTWARE"),
                ("Serbia Croatia startup ecosystem 2026", "🇷🇸 CEE ECOSYSTEM")
            ]
            
            sections_content = []
            
            for query, section_title in search_queries:
                try:
                    # In a real implementation, this would call Brave Search API
                    news_items = await self._search_news(query)
                    if news_items:
                        section_lines = [f"\n{section_title}"]
                        for item in news_items[:1]:  # One item per section
                            section_lines.append(f"• {item['headline']} — {item['summary']} ({item['source']})")
                        sections_content.append("\n".join(section_lines))
                except Exception as e:
                    logger.warning(f"Failed to get news for {query}: {e}")
                    continue
            
            if sections_content:
                lines.extend(sections_content)
            else:
                lines.append("\n• Market data temporarily unavailable")
            
            # Add relevant insights
            relevant_section = await self._get_relevant_insights()
            if relevant_section:
                lines.append(f"\n💡 RELEVANT TO YOU\n{relevant_section}")
            
            return "\n".join(lines)
            
        except Exception as e:
            logger.error(f"Failed to generate market digest: {e}")
            return "📰 MARKET PULSE\n• Market intelligence temporarily unavailable"
    
    async def _search_news(self, query: str) -> List[Dict[str, Any]]:
        """Search for news using Brave Search API or fallback to mock data."""
        try:
            if self.brave_api_key:
                # TODO: Implement actual Brave Search API call
                # import httpx
                # async with httpx.AsyncClient() as client:
                #     response = await client.get(
                #         "https://api.search.brave.com/res/v1/web/search",
                #         headers={"X-Subscription-Token": self.brave_api_key},
                #         params={"q": query, "count": 3}
                #     )
                #     data = response.json()
                #     return self._parse_brave_results(data)
                pass
            
            # Fallback to mock data for development
            return await self._get_mock_news(query)
            
        except Exception as e:
            logger.error(f"Failed to search news for query '{query}': {e}")
            return []
    
    async def _get_mock_news(self, query: str) -> List[Dict[str, Any]]:
        """Generate mock news data for development."""
        mock_data = {
            "hospitality technology POS venue management 2026": [
                {
                    "headline": "Restaurant Tech Consolidation Accelerates in 2026",
                    "summary": "Major POS providers merge to offer integrated venue management solutions",
                    "source": "Restaurant Business"
                }
            ],
            "event ticketing technology 2026": [
                {
                    "headline": "AI-Powered Dynamic Pricing Transforms Event Ticketing",
                    "summary": "Machine learning algorithms optimize ticket prices in real-time based on demand",
                    "source": "EventTech Weekly"
                }
            ],
            "enterprise AI LLM 2026": [
                {
                    "headline": "Enterprise LLM Adoption Surges 300% in Q1 2026",
                    "summary": "Companies rapidly deploy custom language models for business automation",
                    "source": "AI Enterprise Today"
                }
            ],
            "Serbia Croatia startup ecosystem 2026": [
                {
                    "headline": "Balkan Tech Startups Raise Record €2.3B in 2026",
                    "summary": "Regional venture capital funding reaches all-time high with focus on AI and fintech",
                    "source": "SEE Tech Report"
                }
            ]
        }
        
        return mock_data.get(query, [])
    
    async def _get_relevant_insights(self) -> Optional[str]:
        """Get insights relevant to Spawn/Wafian/Baristika context."""
        insights = [
            "Event ticketing platforms integrating with hospitality POS systems - potential synergy for Wafian + Baristika",
            "AI consulting demand growing 40% annually - opportunity for Spawn Solutions expansion"
        ]
        
        return "\n".join(f"• {insight}" for insight in insights[:2])
    
    async def run_research(self, topic: str, depth: str, user_id: int, db_session: AsyncSession) -> str:
        """Run market research and return formatted report."""
        try:
            if depth == "quick":
                # Single search, 200-word summary
                results = await self._search_news(topic)
                
                if results:
                    summary = f"Quick Research: {topic}\n\n"
                    for result in results[:1]:
                        summary += f"Recent Development: {result['headline']}\n"
                        summary += f"Summary: {result['summary']}\n"
                        summary += f"Source: {result['source']}\n\n"
                    
                    summary += f"This quick research overview covers the latest developments in {topic}. "
                    summary += "For deeper analysis, request a 'standard' or 'comprehensive' research depth."
                    
                    # Save to database
                    research = MarketResearch(
                        user_id=user_id,
                        topic=topic,
                        depth=depth,
                        summary=summary,
                        sources={"results": results, "search_count": 1},
                        completed_at=datetime.utcnow()
                    )
                    db_session.add(research)
                    await db_session.commit()
                    
                    return summary
                else:
                    return f"Quick research for '{topic}' found no recent developments. Try a different topic or search terms."
            
            elif depth == "standard":
                # 3 searches, 500-word structured report
                search_variations = [
                    topic,
                    f"{topic} trends 2026",
                    f"{topic} market analysis"
                ]
                
                all_results = []
                for search_query in search_variations:
                    results = await self._search_news(search_query)
                    all_results.extend(results)
                
                if all_results:
                    report = f"Standard Research Report: {topic}\n\n"
                    report += "Executive Summary:\n"
                    report += f"This report analyzes current trends and developments in {topic} "
                    report += "based on recent market intelligence and industry sources.\n\n"
                    
                    report += "Key Findings:\n"
                    for i, result in enumerate(all_results[:3], 1):
                        report += f"{i}. {result['headline']}\n"
                        report += f"   {result['summary']}\n"
                        report += f"   Source: {result['source']}\n\n"
                    
                    report += "Market Implications:\n"
                    report += f"The research indicates significant activity in the {topic} space, "
                    report += "suggesting opportunities for strategic positioning and potential partnerships.\n\n"
                    
                    report += f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}"
                    
                    # Save to database
                    research = MarketResearch(
                        user_id=user_id,
                        topic=topic,
                        depth=depth,
                        summary=report,
                        sources={"results": all_results, "search_count": 3},
                        completed_at=datetime.utcnow()
                    )
                    db_session.add(research)
                    await db_session.commit()
                    
                    return report
                else:
                    return f"Standard research for '{topic}' found limited information. Consider refining your search terms."
            
            else:  # comprehensive
                return f"Comprehensive research for '{topic}' would provide extensive multi-dimensional analysis. This feature is planned for future implementation."
                
        except Exception as e:
            logger.error(f"Research execution failed for '{topic}': {e}")
            return f"Research failed for '{topic}': {str(e)}"


class MarketIntelManager:
    """Manages market intelligence collection."""
    
    def __init__(self):
        pass
    
    async def collect_intelligence(self):
        """Collect market intelligence for pending research requests."""
        try:
            async for db_session in get_db_session():
                # Get pending research requests
                pending_research = await self._get_pending_research(db_session)
                
                if not pending_research:
                    logger.info("No pending research requests")
                    return
                
                logger.info(f"Processing {len(pending_research)} research requests")
                
                for research in pending_research:
                    await self._process_research_request(research, db_session)
                
                await db_session.commit()
                break
                
        except Exception as e:
            logger.error(f"Market intelligence collection failed: {e}", exc_info=True)
    
    async def _get_pending_research(self, db_session: AsyncSession) -> List[MarketResearch]:
        """Get pending research requests."""
        query = select(MarketResearch).where(
            MarketResearch.completed_at.is_(None)
        ).order_by(MarketResearch.requested_at.asc())
        
        result = await db_session.execute(query)
        return result.scalars().all()
    
    async def _process_research_request(self, research: MarketResearch, db_session: AsyncSession):
        """Process a single research request."""
        try:
            logger.info(f"Processing research: {research.topic}")
            
            # Generate mock research summary based on topic
            summary = await self._generate_research_summary(research.topic, research.depth)
            sources = await self._generate_mock_sources(research.topic)
            
            # Update research record
            research.summary = summary
            research.sources = sources
            research.completed_at = datetime.utcnow()
            
            logger.info(f"Completed research: {research.topic}")
            
        except Exception as e:
            logger.error(f"Failed to process research {research.id}: {e}")
            research.summary = f"Error processing research: {str(e)}"
            research.completed_at = datetime.utcnow()
    
    async def _generate_research_summary(self, topic: str, depth: str) -> str:
        """Generate research summary (placeholder implementation)."""
        # This is a placeholder. In a real implementation, this would:
        # 1. Call OpenAI/Anthropic APIs for research
        # 2. Search web APIs
        # 3. Analyze market data
        # 4. Generate comprehensive summaries
        
        if depth == "quick":
            return f"""Quick Research Summary: {topic}

This is a placeholder research summary for the topic '{topic}'. In a production implementation, this would contain:

• Market overview and key trends
• Recent developments and news
• Key players and competitors  
• Market size and growth projections
• Relevant opportunities and risks

The research would be gathered from multiple sources including industry reports, news articles, and market data providers.

Research depth: {depth}
Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}"""
        
        elif depth == "detailed":
            return f"""Detailed Research Report: {topic}

Executive Summary:
This comprehensive research report covers {topic} with in-depth analysis across multiple dimensions.

Market Overview:
[Detailed market analysis would go here]

Key Trends:
[Major trends and developments]

Competitive Landscape:
[Analysis of key players and market dynamics]

Opportunities & Risks:
[Investment opportunities and potential risks]

Financial Analysis:
[Market size, growth rates, financial metrics]

Regulatory Environment:
[Relevant regulations and policy impacts]

Future Outlook:
[Projections and forecasts]

Research depth: {depth}
Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}"""
        
        else:  # comprehensive
            return f"""Comprehensive Research Analysis: {topic}

This would be an extensive multi-page report covering all aspects of {topic} including detailed market analysis, competitive intelligence, financial modeling, and strategic recommendations.

Research depth: {depth}
Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}"""
    
    async def _generate_mock_sources(self, topic: str) -> Dict[str, Any]:
        """Generate mock research sources."""
        return {
            "web_sources": [
                {
                    "title": f"{topic} - Market Analysis",
                    "url": "https://example.com/market-analysis",
                    "date": datetime.utcnow().isoformat(),
                    "source": "Industry Report"
                },
                {
                    "title": f"Recent developments in {topic}",
                    "url": "https://example.com/news",
                    "date": datetime.utcnow().isoformat(),
                    "source": "News Article"
                }
            ],
            "data_sources": [
                "Market research databases",
                "Industry reports",
                "Financial data providers"
            ],
            "generated_at": datetime.utcnow().isoformat()
        }