import os
import logging
from typing import Optional, BinaryIO
from datetime import datetime

import boto3
from botocore.exceptions import ClientError

logger = logging.getLogger(__name__)


class SpacesClient:
    """Digital Ocean Spaces client for file storage."""
    
    def __init__(self):
        self.endpoint_url = os.getenv("DO_SPACES_ENDPOINT")
        self.bucket_name = os.getenv("DO_SPACES_BUCKET")
        self.access_key = os.getenv("DO_SPACES_KEY")
        self.secret_key = os.getenv("DO_SPACES_SECRET")
        
        if not all([self.endpoint_url, self.bucket_name, self.access_key, self.secret_key]):
            raise ValueError("Missing required DO Spaces configuration")
        
        self.client = boto3.client(
            's3',
            endpoint_url=self.endpoint_url,
            aws_access_key_id=self.access_key,
            aws_secret_access_key=self.secret_key,
            region_name='fra1'
        )
    
    async def upload_file(
        self,
        file_data: BinaryIO,
        key: str,
        content_type: Optional[str] = None,
        metadata: Optional[dict] = None
    ) -> str:
        """Upload a file to Spaces and return the URL."""
        try:
            extra_args = {}
            
            if content_type:
                extra_args['ContentType'] = content_type
            
            if metadata:
                extra_args['Metadata'] = metadata
            
            # Add timestamp to metadata
            if 'Metadata' not in extra_args:
                extra_args['Metadata'] = {}
            extra_args['Metadata']['uploaded_at'] = datetime.utcnow().isoformat()
            
            self.client.upload_fileobj(
                file_data,
                self.bucket_name,
                key,
                ExtraArgs=extra_args
            )
            
            # Return public URL
            return f"{self.endpoint_url.replace('https://', 'https://' + self.bucket_name + '.')}/{key}"
            
        except ClientError as e:
            logger.error(f"Failed to upload file {key}: {e}")
            raise
    
    async def download_file(self, key: str) -> bytes:
        """Download a file from Spaces."""
        try:
            response = self.client.get_object(Bucket=self.bucket_name, Key=key)
            return response['Body'].read()
        except ClientError as e:
            logger.error(f"Failed to download file {key}: {e}")
            raise
    
    async def delete_file(self, key: str) -> bool:
        """Delete a file from Spaces."""
        try:
            self.client.delete_object(Bucket=self.bucket_name, Key=key)
            return True
        except ClientError as e:
            logger.error(f"Failed to delete file {key}: {e}")
            return False
    
    async def file_exists(self, key: str) -> bool:
        """Check if a file exists in Spaces."""
        try:
            self.client.head_object(Bucket=self.bucket_name, Key=key)
            return True
        except ClientError:
            return False
    
    def generate_presigned_url(
        self,
        key: str,
        expiration: int = 3600,
        http_method: str = 'GET'
    ) -> str:
        """Generate a presigned URL for temporary access."""
        try:
            return self.client.generate_presigned_url(
                http_method.lower() + '_object',
                Params={'Bucket': self.bucket_name, 'Key': key},
                ExpiresIn=expiration
            )
        except ClientError as e:
            logger.error(f"Failed to generate presigned URL for {key}: {e}")
            raise


# Global instance
spaces_client = SpacesClient()