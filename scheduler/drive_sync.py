import logging
from datetime import datetime, timezone
from typing import Dict, Any, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from db.session import get_db_session
from db.models import DocumentIndex, DocumentChunk
from rag.indexer import DriveIndexer

logger = logging.getLogger(__name__)


class DriveSync:
    """Manages Google Drive document synchronization scheduling."""
    
    def __init__(self):
        self.indexer = DriveIndexer()
    
    async def run_incremental_sync(self):
        """Run incremental sync - only process files modified since last sync."""
        try:
            logger.info("Starting incremental Drive sync")
            
            async for db_session in get_db_session():
                start_time = datetime.now(timezone.utc)
                
                await self.indexer.run_incremental_sync(db_session)
                
                # Log stats
                stats = await self.get_sync_stats(db_session)
                duration = (datetime.now(timezone.utc) - start_time).total_seconds()
                
                logger.info(f"Incremental sync completed in {duration:.1f}s")
                logger.info(f"Documents indexed: {stats.get('documents_indexed', 0)}")
                logger.info(f"Total chunks: {stats.get('chunks_total', 0)}")
                
                break
                
        except Exception as e:
            logger.error(f"Incremental sync failed: {e}", exc_info=True)
    
    async def run_full_sync(self):
        """Run full sync - process all files in priority folders."""
        try:
            logger.info("Starting full Drive sync")
            
            async for db_session in get_db_session():
                start_time = datetime.now(timezone.utc)
                
                await self.indexer.run_full_sync(db_session)
                
                # Log stats
                stats = await self.get_sync_stats(db_session)
                duration = (datetime.now(timezone.utc) - start_time).total_seconds()
                
                logger.info(f"Full sync completed in {duration:.1f}s")
                logger.info(f"Documents indexed: {stats.get('documents_indexed', 0)}")
                logger.info(f"Total chunks: {stats.get('chunks_total', 0)}")
                
                break
                
        except Exception as e:
            logger.error(f"Full sync failed: {e}", exc_info=True)
    
    async def get_sync_stats(self, db_session: AsyncSession) -> Dict[str, Any]:
        """Get synchronization statistics."""
        try:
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
            
            # Documents indexed (successful status)
            documents_indexed = status_counts.get('indexed', 0)
            
            return {
                "documents_indexed": documents_indexed,
                "documents_by_status": status_counts,
                "chunks_total": total_chunks,
                "last_sync_time": last_sync_time.isoformat() if last_sync_time else None,
                "sync_timestamp": datetime.now(timezone.utc).isoformat()
            }
            
        except Exception as e:
            logger.error(f"Failed to get sync stats: {e}")
            return {
                "error": str(e),
                "sync_timestamp": datetime.now(timezone.utc).isoformat()
            }


# Entry point for standalone execution
async def main():
    """Main entry point for the Drive sync scheduler."""
    import asyncio
    
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    sync = DriveSync()
    
    try:
        # Run periodic sync every hour
        while True:
            await sync.run_incremental_sync()
            
            # Wait 1 hour before next sync
            await asyncio.sleep(3600)
            
    except KeyboardInterrupt:
        logger.info("Drive sync scheduler stopped")
    except Exception as e:
        logger.error(f"Drive sync scheduler error: {e}", exc_info=True)


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())