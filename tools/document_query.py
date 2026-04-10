import os
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, func, desc

import anthropic

from .base import BaseTool, ToolResult, UserContext
from .registry import register_tool
from db.models import DocumentIndex, DocumentChunk
from rag.retriever import Retriever

# Function implementations for the tools (not class-based tools)

async def document_query(query: str, folder_filter: Optional[str] = None) -> str:
    """Semantic search over documents with Claude-powered answer generation."""
    from db.session import get_db_session
    
    async for db_session in get_db_session():
        try:
            retriever = Retriever()
            
            # Perform semantic search
            results = await retriever.query(
                query_text=query,
                session=db_session,
                top_k=5,
                folder_filter=folder_filter
            )
            
            if not results:
                return "📄 No relevant documents found for your query."
            
            # Format context for Claude
            context = retriever.format_results_for_context(results)
            
            # Generate answer using Claude
            client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))
            
            prompt = f"""Based on the following document excerpts, please answer the user's question: "{query}"

Document excerpts:
{context}

Please provide a clear, comprehensive answer based on the information in these documents. If the documents don't contain enough information to fully answer the question, acknowledge what information is available and what is missing.

Answer the question directly and cite relevant information from the documents."""

            response = client.messages.create(
                model="claude-3-5-sonnet-20241022",
                max_tokens=1000,
                temperature=0.1,
                messages=[
                    {"role": "user", "content": prompt}
                ]
            )
            
            answer = response.content[0].text if response.content else "Unable to generate answer"
            
            # Format response for Telegram
            sources = []
            for result in results:
                relevance = int(result['similarity'] * 100)
                sources.append(f"• {result['document_name']} (relevance: {relevance}%)")
            
            # Get sync stats
            stats = await _get_sync_stats(db_session)
            last_sync = stats.get('last_sync_time')
            if last_sync:
                last_sync_dt = datetime.fromisoformat(last_sync.replace('Z', '+00:00'))
                time_ago = _time_ago(last_sync_dt)
                sync_info = f"_Last synced: {time_ago}_"
            else:
                sync_info = "_No sync data available_"
            
            formatted_response = f"""📄 *{answer}*

Sources:
{chr(10).join(sources)}

{sync_info}"""
            
            return formatted_response
            
        except Exception as e:
            return f"📄 Error searching documents: {str(e)}"
        finally:
            break

async def document_list(limit: int = 10) -> str:
    """List recently indexed documents."""
    from db.session import get_db_session
    
    async for db_session in get_db_session():
        try:
            query = select(DocumentIndex).where(
                DocumentIndex.status == 'indexed'
            ).order_by(desc(DocumentIndex.last_indexed)).limit(limit)
            
            result = await db_session.execute(query)
            documents = result.scalars().all()
            
            if not documents:
                return "📄 No indexed documents found."
            
            doc_list = []
            for doc in documents:
                size_mb = (doc.size_bytes / 1024 / 1024) if doc.size_bytes else 0
                chunks = doc.chunk_count or 0
                indexed_time = _time_ago(doc.last_indexed) if doc.last_indexed else "Unknown"
                
                doc_list.append(
                    f"• *{doc.name}*\n"
                    f"  📁 {doc.folder_path}\n"
                    f"  📊 {chunks} chunks, {size_mb:.1f}MB\n"
                    f"  🕒 Indexed {indexed_time}"
                )
            
            stats = await _get_sync_stats(db_session)
            total_docs = stats.get('documents_indexed', 0)
            total_chunks = stats.get('chunks_total', 0)
            
            header = f"📄 *Recent Documents* ({len(documents)}/{total_docs} total, {total_chunks} chunks)"
            
            return f"{header}\n\n" + "\n\n".join(doc_list)
            
        except Exception as e:
            return f"📄 Error listing documents: {str(e)}"
        finally:
            break

async def document_status() -> str:
    """Show document sync statistics."""
    from db.session import get_db_session
    
    async for db_session in get_db_session():
        try:
            stats = await _get_sync_stats(db_session)
            
            status_counts = stats.get('documents_by_status', {})
            total_chunks = stats.get('chunks_total', 0)
            last_sync = stats.get('last_sync_time')
            
            # Format status breakdown
            status_lines = []
            for status, count in status_counts.items():
                emoji = {
                    'indexed': '✅',
                    'pending': '⏳',
                    'error': '❌',
                    'empty': '📄'
                }.get(status, '❓')
                status_lines.append(f"{emoji} {status.title()}: {count}")
            
            if last_sync:
                last_sync_dt = datetime.fromisoformat(last_sync.replace('Z', '+00:00'))
                sync_info = f"🕒 Last sync: {_time_ago(last_sync_dt)}"
            else:
                sync_info = "🕒 No sync data available"
            
            response = f"""📊 *Document Status*

{chr(10).join(status_lines)}
📝 Total chunks: {total_chunks}

{sync_info}"""
            
            return response
            
        except Exception as e:
            return f"📊 Error getting status: {str(e)}"
        finally:
            break

async def _get_sync_stats(db_session: AsyncSession) -> Dict[str, Any]:
    """Get synchronization statistics."""
    # Count documents by status
    status_query = select(
        DocumentIndex.status,
        func.count(DocumentIndex.id).label('count')
    ).group_by(DocumentIndex.status)
    
    status_result = await db_session.execute(status_query)
    status_counts = {row.status: row.count for row in status_result.fetchall()}
    
    # Total chunks
    chunk_query = select(func.count(DocumentChunk.id))
    chunk_result = await db_session.execute(chunk_query)
    total_chunks = chunk_result.scalar() or 0
    
    # Last sync time
    last_sync_query = select(func.max(DocumentIndex.last_indexed))
    last_sync_result = await db_session.execute(last_sync_query)
    last_sync_time = last_sync_result.scalar()
    
    return {
        "documents_indexed": status_counts.get('indexed', 0),
        "documents_by_status": status_counts,
        "chunks_total": total_chunks,
        "last_sync_time": last_sync_time.isoformat() if last_sync_time else None
    }

def _time_ago(dt: datetime) -> str:
    """Format datetime as time ago string."""
    now = datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    
    diff = now - dt
    
    if diff.days > 0:
        return f"{diff.days}d ago"
    elif diff.seconds > 3600:
        hours = diff.seconds // 3600
        return f"{hours}h ago"
    elif diff.seconds > 60:
        minutes = diff.seconds // 60
        return f"{minutes}m ago"
    else:
        return "just now"


# Keep the original class-based tools for compatibility

@register_tool
class QueryDocumentsTool(BaseTool):
    """Tool to query documents using semantic search."""
    
    @property
    def name(self) -> str:
        return "query_documents"
    
    @property
    def description(self) -> str:
        return "Search documents using semantic similarity"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "query": {"type": "string", "description": "Search query"},
            "folder_filter": {"type": "string", "description": "Filter by folder name", "required": False}
        }
    
    @property
    def required_parameters(self) -> List[str]:
        return ["query"]
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        query = parameters["query"]
        folder_filter = parameters.get("folder_filter")
        
        try:
            result = await document_query(query, folder_filter)
            return ToolResult.success(result)
        except Exception as e:
            return ToolResult.error(f"Document query failed: {str(e)}")


@register_tool
class ListDocumentsTool(BaseTool):
    """Tool to list indexed documents."""
    
    @property
    def name(self) -> str:
        return "list_documents"
    
    @property
    def description(self) -> str:
        return "List all indexed documents"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "limit": {"type": "integer", "description": "Maximum number of documents", "required": False}
        }
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        limit = parameters.get("limit", 10)
        
        try:
            result = await document_list(limit)
            return ToolResult.success(result)
        except Exception as e:
            return ToolResult.error(f"Document listing failed: {str(e)}")


@register_tool
class DocumentStatusTool(BaseTool):
    """Tool to show document sync status."""
    
    @property
    def name(self) -> str:
        return "document_status"
    
    @property
    def description(self) -> str:
        return "Show document sync statistics and status"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {}
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        try:
            result = await document_status()
            return ToolResult.success(result)
        except Exception as e:
            return ToolResult.error(f"Document status failed: {str(e)}")