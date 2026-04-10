import os
import json
import logging
from datetime import datetime, timezone
from typing import List, Optional, Dict, Any

from google.auth.transport.requests import Request
from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, delete, func

from db.models import DocumentIndex, DocumentChunk
from .extractor import ContentExtractor
from .embedder import Embedder

logger = logging.getLogger(__name__)


class DriveIndexer:
    """Google Drive document indexer with authentication and RAG processing."""
    
    def __init__(self):
        self.extractor = ContentExtractor()
        self.embedder = Embedder()
        
        # Google Drive configuration
        self.service_account_json = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON")
        self.delegated_user = os.getenv("GOOGLE_DELEGATED_USER")
        self.priority_folders = os.getenv("GDRIVE_PRIORITY_FOLDERS", "Contracts,Clients,Financial Models,Proposals,Wafian,Baristika,Herald,CCH").split(",")
        self.max_file_size_mb = int(os.getenv("GDRIVE_MAX_FILE_SIZE_MB", "50"))
        
        self.supported_mime_types = {
            'application/vnd.google-apps.document': 'text/plain',
            'application/vnd.google-apps.spreadsheet': 'text/csv',
            'application/pdf': 'application/pdf',
            'text/plain': 'text/plain',
            'text/markdown': 'text/markdown',
            'application/vnd.openxmlformats-officedocument.wordprocessingml.document': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
        }
        
        self._service = None
    
    def _get_drive_service(self):
        """Get authenticated Google Drive service."""
        if self._service is not None:
            return self._service
        
        if not self.service_account_json or not self.delegated_user:
            logger.error("Google Drive credentials not configured")
            return None
        
        try:
            # Parse service account JSON
            service_account_info = json.loads(self.service_account_json)
            
            # Create credentials with domain-wide delegation
            credentials = Credentials.from_service_account_info(
                service_account_info,
                scopes=['https://www.googleapis.com/auth/drive.readonly']
            )
            
            # Delegate to the specified user
            delegated_credentials = credentials.with_subject(self.delegated_user)
            
            # Build the service
            self._service = build('drive', 'v3', credentials=delegated_credentials)
            logger.info("Successfully authenticated with Google Drive")
            return self._service
            
        except Exception as e:
            logger.error(f"Failed to authenticate with Google Drive: {e}")
            return None
    
    async def run_full_sync(self, db_session: AsyncSession):
        """Run full synchronization of priority folders."""
        logger.info("Starting full Drive sync...")
        
        service = self._get_drive_service()
        if not service:
            return
        
        try:
            # Get all files from priority folders
            all_files = []
            for folder_name in self.priority_folders:
                folder_files = self._list_folder_files(service, folder_name.strip())
                all_files.extend(folder_files)
            
            logger.info(f"Found {len(all_files)} files in priority folders")
            
            # Process each file
            processed = 0
            errors = 0
            
            for file_info in all_files:
                try:
                    await self._process_file(service, file_info, db_session)
                    processed += 1
                    
                    if processed % 10 == 0:
                        logger.info(f"Processed {processed}/{len(all_files)} files")
                        await db_session.commit()
                        
                except Exception as e:
                    logger.error(f"Failed to process file {file_info.get('name', 'unknown')}: {e}")
                    errors += 1
            
            await db_session.commit()
            logger.info(f"Full sync completed. Processed: {processed}, Errors: {errors}")
            
        except Exception as e:
            logger.error(f"Full sync failed: {e}")
    
    async def run_incremental_sync(self, db_session: AsyncSession):
        """Run incremental sync for modified files only."""
        logger.info("Starting incremental Drive sync...")
        
        service = self._get_drive_service()
        if not service:
            return
        
        try:
            # Get last sync time from database
            query = select(func.max(DocumentIndex.last_indexed))
            result = await db_session.execute(query)
            last_sync = result.scalar()
            
            if last_sync:
                last_sync_iso = last_sync.strftime('%Y-%m-%dT%H:%M:%S.%fZ')
                logger.info(f"Checking for files modified since {last_sync_iso}")
            else:
                logger.info("No previous sync found, running as full sync")
                return await self.run_full_sync(db_session)
            
            # Get modified files
            modified_files = []
            for folder_name in self.priority_folders:
                folder_files = self._list_folder_files(
                    service, 
                    folder_name.strip(),
                    modified_time=last_sync_iso
                )
                modified_files.extend(folder_files)
            
            logger.info(f"Found {len(modified_files)} modified files")
            
            # Process modified files
            processed = 0
            for file_info in modified_files:
                try:
                    # Delete old chunks for re-indexing
                    existing_doc = await self._get_document_by_drive_id(db_session, file_info['id'])
                    if existing_doc:
                        await self._clear_existing_chunks(existing_doc.id, db_session)
                    
                    await self._process_file(service, file_info, db_session)
                    processed += 1
                    
                except Exception as e:
                    logger.error(f"Failed to process modified file {file_info.get('name', 'unknown')}: {e}")
            
            await db_session.commit()
            logger.info(f"Incremental sync completed. Processed: {processed} files")
            
        except Exception as e:
            logger.error(f"Incremental sync failed: {e}")
    
    def _list_folder_files(self, service, folder_name: str, modified_time: Optional[str] = None) -> List[Dict[str, Any]]:
        """List files in a specific folder."""
        try:
            # Find folder by name
            folder_query = f"name='{folder_name}' and mimeType='application/vnd.google-apps.folder'"
            folder_results = service.files().list(q=folder_query, fields="files(id, name)").execute()
            
            folders = folder_results.get('files', [])
            if not folders:
                logger.warning(f"Folder '{folder_name}' not found")
                return []
            
            folder_id = folders[0]['id']
            
            # Build query for files in this folder
            query_parts = [f"'{folder_id}' in parents"]
            
            # Filter by supported MIME types
            mime_type_conditions = [f"mimeType='{mime}'" for mime in self.supported_mime_types.keys()]
            query_parts.append(f"({' or '.join(mime_type_conditions)})")
            
            # Add modified time filter for incremental sync
            if modified_time:
                query_parts.append(f"modifiedTime > '{modified_time}'")
            
            query = ' and '.join(query_parts)
            
            # List files
            files = []
            page_token = None
            
            while True:
                results = service.files().list(
                    q=query,
                    fields="nextPageToken, files(id, name, mimeType, modifiedTime, size, parents)",
                    pageToken=page_token,
                    pageSize=100
                ).execute()
                
                batch_files = results.get('files', [])
                
                for file_info in batch_files:
                    # Check file size
                    size = int(file_info.get('size', 0)) if file_info.get('size') else 0
                    if size > self.max_file_size_mb * 1024 * 1024:
                        logger.info(f"Skipping large file: {file_info['name']} ({size / 1024 / 1024:.1f}MB)")
                        continue
                    
                    file_info['folder_path'] = f"/{folder_name}"
                    files.append(file_info)
                
                page_token = results.get('nextPageToken')
                if not page_token:
                    break
            
            logger.info(f"Found {len(files)} files in folder '{folder_name}'")
            return files
            
        except HttpError as e:
            logger.error(f"Failed to list files in folder '{folder_name}': {e}")
            return []
    
    async def _process_file(self, service, file_info: Dict[str, Any], db_session: AsyncSession):
        """Process a single Drive file."""
        try:
            drive_file_id = file_info['id']
            file_name = file_info['name']
            mime_type = file_info['mimeType']
            
            # Check if we already have this document
            existing_doc = await self._get_document_by_drive_id(db_session, drive_file_id)
            
            modified_time = datetime.fromisoformat(file_info['modifiedTime'].replace('Z', '+00:00'))
            
            if existing_doc:
                # Update existing document
                existing_doc.name = file_name
                existing_doc.mime_type = mime_type
                existing_doc.folder_path = file_info.get('folder_path', '/')
                existing_doc.last_modified = modified_time
                existing_doc.size_bytes = int(file_info.get('size', 0)) if file_info.get('size') else 0
                existing_doc.status = 'pending'
                document = existing_doc
            else:
                # Create new document record
                document = DocumentIndex(
                    drive_file_id=drive_file_id,
                    name=file_name,
                    mime_type=mime_type,
                    folder_path=file_info.get('folder_path', '/'),
                    last_modified=modified_time,
                    size_bytes=int(file_info.get('size', 0)) if file_info.get('size') else 0,
                    status='pending'
                )
                db_session.add(document)
                await db_session.flush()  # Get the ID
            
            # Download and process content
            content = self._download_file_content(service, drive_file_id, mime_type)
            
            if not content:
                logger.warning(f"No content downloaded for {file_name}")
                document.status = 'empty'
                document.error_message = 'No content downloaded'
                return
            
            # Extract text
            export_mime_type = self.supported_mime_types.get(mime_type, mime_type)
            text_content = self.extractor.extract(content, export_mime_type)
            
            if not text_content.strip():
                logger.warning(f"No text extracted from {file_name}")
                document.status = 'empty'
                document.error_message = 'No text content extracted'
                return
            
            # Chunk the text
            chunks = self.extractor.chunk_text(text_content)
            
            if not chunks:
                logger.warning(f"No chunks created from {file_name}")
                document.status = 'empty'
                document.error_message = 'No chunks created'
                return
            
            # Generate embeddings
            embeddings = await self.embedder.embed_batch(chunks)
            
            # Save chunks with embeddings
            saved_chunks = 0
            for i, chunk_text in enumerate(chunks):
                embedding = embeddings[i] if i < len(embeddings) and embeddings[i] else None
                
                if not embedding:
                    logger.warning(f"Failed to generate embedding for chunk {i} in {file_name}")
                    continue
                
                document_chunk = DocumentChunk(
                    document_id=document.id,
                    chunk_index=i,
                    content=chunk_text,
                    embedding=embedding,
                    token_count=len(self.extractor.tokenizer.encode(chunk_text))
                )
                
                db_session.add(document_chunk)
                saved_chunks += 1
            
            # Update document status
            document.status = 'indexed'
            document.last_indexed = datetime.now(timezone.utc)
            document.chunk_count = saved_chunks
            document.error_message = None
            
            logger.info(f"Successfully indexed {file_name} with {saved_chunks} chunks")
            
        except Exception as e:
            logger.error(f"Failed to process file {file_info.get('name', 'unknown')}: {e}")
            if 'document' in locals():
                document.status = 'error'
                document.error_message = str(e)
    
    def _download_file_content(self, service, file_id: str, mime_type: str) -> Optional[bytes]:
        """Download file content from Google Drive."""
        try:
            if mime_type in ['application/vnd.google-apps.document', 'application/vnd.google-apps.spreadsheet']:
                # Export Google Docs/Sheets
                export_mime_type = self.supported_mime_types[mime_type]
                request = service.files().export_media(fileId=file_id, mimeType=export_mime_type)
            else:
                # Download regular files
                request = service.files().get_media(fileId=file_id)
            
            content = request.execute()
            return content
            
        except HttpError as e:
            logger.error(f"Failed to download file {file_id}: {e}")
            return None
    
    async def _get_document_by_drive_id(self, db_session: AsyncSession, drive_file_id: str) -> Optional[DocumentIndex]:
        """Get document by Google Drive file ID."""
        query = select(DocumentIndex).where(DocumentIndex.drive_file_id == drive_file_id)
        result = await db_session.execute(query)
        return result.scalar_one_or_none()
    
    async def _clear_existing_chunks(self, document_id, db_session: AsyncSession):
        """Clear existing chunks for a document."""
        try:
            delete_query = delete(DocumentChunk).where(DocumentChunk.document_id == document_id)
            result = await db_session.execute(delete_query)
            if result.rowcount > 0:
                logger.info(f"Cleared {result.rowcount} existing chunks for document {document_id}")
        except Exception as e:
            logger.error(f"Failed to clear existing chunks: {e}")


# Compatibility alias
DocumentIndexer = DriveIndexer