"""
Storage client abstraction supporting S3 and local filesystem.
Provides secure document storage with path-traversal protection,
magic-number content-type validation, and presigned URL generation.
"""
import os
import re
import mimetypes
from abc import ABC, abstractmethod
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, BinaryIO, Union, Dict, Any
from urllib.parse import urlsplit, urlunsplit

import boto3
from botocore.exceptions import ClientError
from PIL import Image
from mypy_boto3_s3.client import S3Client
from mypy_boto3_s3.service_resource import S3ServiceResource

from src.automation.config import settings
from src.automation.services.exceptions import StorageError
try:
    from src.automation.models.evidence import EvidenceRecord
    from src.automation.models.document import Document
except ImportError:
    # Circular import fallback - define minimal types
    from typing import Any as EvidenceRecord
    from typing import Any as Document


class StorageBackend(ABC):
    """Abstract base class for storage backends."""

    @abstractmethod
    def upload_file(
        self,
        file_data: BinaryIO,
        filename: str,
        content_type: Optional[str] = None,
        metadata: Optional[Dict[str, str]] = None
    ) -> str:
        """Upload a file to storage.

        Args:
            file_data: File data as binary stream
            filename: Original filename
            content_type: Optional content type (will be validated)
            metadata: Optional metadata dictionary

        Returns:
            Storage path/URL for the uploaded file
        """
        pass

    @abstractmethod
    def download_file(self, storage_path: str) -> BinaryIO:
        """Download a file from storage.

        Args:
            storage_path: Storage path/URL

        Returns:
            File data as binary stream
        """
        pass

    @abstractmethod
    def delete_file(self, storage_path: str) -> bool:
        """Delete a file from storage.

        Args:
            storage_path: Storage path/URL

        Returns:
            True if deleted, False if not found
        """
        pass

    @abstractmethod
    def generate_presigned_url(
        self,
        storage_path: str,
        expires_in: int = 3600
    ) -> Optional[str]:
        """Generate a presigned URL for temporary access.

        Args:
            storage_path: Storage path/URL
            expires_in: Expiry time in seconds (default: 1 hour)

        Returns:
            Presigned URL or None if generation fails
        """
        pass

    @abstractmethod
    def get_file_metadata(self, storage_path: str) -> Dict[str, Any]:
        """Get metadata for a stored file.

        Args:
            storage_path: Storage path/URL

        Returns:
            Dictionary with metadata (size, content_type, last_modified, etc.)
        """
        pass


class LocalStorageBackend(StorageBackend):
    """Local filesystem storage backend."""

    def __init__(self, base_path: str):
        """Initialize local storage backend.

        Args:
            base_path: Base directory for stored files
        """
        self.base_path = Path(base_path).resolve()
        self.base_path.mkdir(parents=True, exist_ok=True)

    def _normalize_path(self, filename: str) -> Path:
        """Normalize filename to prevent path traversal attacks.

        Args:
            filename: Original filename

        Returns:
            Normalized Path object

        Raises:
            StorageError: If path traversal attempt detected
        """
        # Clean filename
        clean_filename = re.sub(r'[^\w\d\.\-\_]', '_', filename)
        clean_filename = clean_filename.strip('.').strip('_')

        # Generate unique filename
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        unique_name = f"{timestamp}_{clean_filename}"

        # Join with base path and resolve
        full_path = (self.base_path / unique_name).resolve()

        # Check for path traversal
        try:
            full_path.relative_to(self.base_path)
        except ValueError:
            raise StorageError(
                f"Potential path traversal attempt detected: {filename}"
            )

        return full_path

    def _validate_content_type(self, file_data: BinaryIO, content_type: Optional[str]) -> str:
        """Validate or detect content type using magic numbers.

        Args:
            file_data: File data as binary stream
            content_type: Provided content type (optional)

        Returns:
            Validated content type

        Raises:
            StorageError: If content type validation fails
        """
        # Read first 1024 bytes for magic number detection
        original_pos = file_data.tell()
        magic_bytes = file_data.read(1024)
        file_data.seek(original_pos)

        # Detect content type from magic bytes
        detected_type = self._detect_content_type(magic_bytes)

        if content_type:
            # Validate provided content type against detected
            if detected_type and detected_type != content_type:
                raise StorageError(
                    f"Content type mismatch: provided '{content_type}', "
                    f"detected '{detected_type}'"
                )
            return content_type
        elif detected_type:
            return detected_type
        else:
            # Fallback to extension detection
            return "application/octet-stream"

    def _detect_content_type(self, data: bytes) -> Optional[str]:
        """Detect content type from magic numbers."""
        # PDF
        if data.startswith(b'%PDF-'):
            return 'application/pdf'
        
        # JPEG
        if data.startswith(b'\xff\xd8\xff'):
            return 'image/jpeg'
        
        # PNG
        if data.startswith(b'\x89PNG\r\n\x1a\n'):
            return 'image/png'
        
        # GIF
        if data.startswith(b'GIF87a') or data.startswith(b'GIF89a'):
            return 'image/gif'
        
        # TIFF
        if data.startswith(b'II\x2a\x00') or data.startswith(b'MM\x00\x2a'):
            return 'image/tiff'
        
        # Microsoft Office documents
        if data.startswith(b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'):
            # Could be .doc, .xls, .ppt
            return 'application/vnd.ms-office'
        
        # DOCX, XLSX, PPTX (ZIP-based)
        if data.startswith(b'PK\x03\x04'):
            # Need to check internal structure for specific type
            return 'application/vnd.openxmlformats-officedocument'
        
        return None

    def upload_file(
        self,
        file_data: BinaryIO,
        filename: str,
        content_type: Optional[str] = None,
        metadata: Optional[Dict[str, str]] = None
    ) -> str:
        """Upload a file to local storage."""
        # Normalize and validate path
        storage_path = self._normalize_path(filename)
        
        # Validate content type
        validated_content_type = self._validate_content_type(file_data, content_type)
        
        # Write file
        try:
            with open(storage_path, 'wb') as f:
                # Read file data in chunks
                chunk_size = 8192
                while True:
                    chunk = file_data.read(chunk_size)
                    if not chunk:
                        break
                    f.write(chunk)
            
            # Store metadata in sidecar file
            if metadata:
                meta_path = storage_path.with_suffix('.meta.json')
                import json
                with open(meta_path, 'w') as f:
                    json.dump({
                        'content_type': validated_content_type,
                        'original_filename': filename,
                        'upload_time': datetime.now().isoformat(),
                        **metadata
                    }, f)
            
            return str(storage_path)
        
        except Exception as e:
            raise StorageError(f"Failed to upload file: {str(e)}")

    def download_file(self, storage_path: str) -> BinaryIO:
        """Download a file from local storage."""
        path = Path(storage_path)
        
        # Security check
        try:
            path.resolve().relative_to(self.base_path.resolve())
        except ValueError:
            raise StorageError("Access denied: file outside storage directory")
        
        if not path.exists():
            raise StorageError(f"File not found: {storage_path}")
        
        try:
            return open(path, 'rb')
        except Exception as e:
            raise StorageError(f"Failed to download file: {str(e)}")

    def delete_file(self, storage_path: str) -> bool:
        """Delete a file from local storage."""
        path = Path(storage_path)
        
        # Security check
        try:
            path.resolve().relative_to(self.base_path.resolve())
        except ValueError:
            return False
        
        try:
            # Delete main file
            if path.exists():
                path.unlink()
            
            # Delete metadata file if exists
            meta_path = path.with_suffix('.meta.json')
            if meta_path.exists():
                meta_path.unlink()
            
            return True
        except Exception:
            return False

    def generate_presigned_url(self, storage_path: str, expires_in: int = 3600) -> Optional[str]:
        """Generate presigned URL for local storage (simulated)."""
        # For local storage, we simulate presigned URLs with file:// schema
        # In production, this would use a web server with authentication
        path = Path(storage_path)
        
        try:
            path.resolve().relative_to(self.base_path.resolve())
        except ValueError:
            return None
        
        if not path.exists():
            return None
        
        # In a real implementation, this would generate a signed token
        # For now, return the file path with a token placeholder
        return f"file://{path}?token=local_simulated&expires={expires_in}"

    def get_file_metadata(self, storage_path: str) -> Dict[str, Any]:
        """Get metadata for a stored file."""
        path = Path(storage_path)
        
        try:
            path.resolve().relative_to(self.base_path.resolve())
        except ValueError:
            raise StorageError("Access denied: file outside storage directory")
        
        if not path.exists():
            raise StorageError(f"File not found: {storage_path}")
        
        try:
            metadata = {
                'size': path.stat().st_size,
                'last_modified': datetime.fromtimestamp(path.stat().st_mtime).isoformat(),
                'path': str(path),
            }
            
            # Try to read metadata from sidecar file
            meta_path = path.with_suffix('.meta.json')
            if meta_path.exists():
                import json
                with open(meta_path, 'r') as f:
                    metadata.update(json.load(f))
            else:
                # Fallback to file extension
                metadata['content_type'] = mimetypes.guess_type(str(path))[0] or 'application/octet-stream'
                metadata['original_filename'] = path.name
            
            return metadata
        except Exception as e:
            raise StorageError(f"Failed to get metadata: {str(e)}")


class S3StorageBackend(StorageBackend):
    """Amazon S3 storage backend."""

    def __init__(self, bucket_name: str):
        """Initialize S3 storage backend.

        Args:
            bucket_name: S3 bucket name
        """
        self.bucket_name = bucket_name
        self.s3_client: S3Client = boto3.client('s3')
        self.s3_resource: S3ServiceResource = boto3.resource('s3')
        
        # Ensure bucket exists
        try:
            self.s3_client.head_bucket(Bucket=bucket_name)
        except ClientError as e:
            error_code = e.response['Error']['Code']
            if error_code == '404':
                # Bucket doesn't exist, create it
                self.s3_client.create_bucket(Bucket=bucket_name)
            else:
                raise StorageError(f"Failed to access S3 bucket: {str(e)}")

    def _generate_s3_key(self, filename: str) -> str:
        """Generate S3 key with timestamp and cleaned filename."""
        # Clean filename
        clean_filename = re.sub(r'[^\w\d\.\-\_]', '_', filename)
        clean_filename = clean_filename.strip('.').strip('_')
        
        # Generate unique key
        timestamp = datetime.now().strftime('%Y/%m/%d/%H%M%S')
        return f"{timestamp}/{clean_filename}"

    def _validate_content_type(self, file_data: BinaryIO, content_type: Optional[str]) -> str:
        """Validate content type using magic numbers."""
        # Same validation as local storage
        original_pos = file_data.tell()
        magic_bytes = file_data.read(1024)
        file_data.seek(original_pos)
        
        # Use LocalStorageBackend's detection logic
        backend = LocalStorageBackend('/tmp')
        detected_type = backend._detect_content_type(magic_bytes)
        
        if content_type:
            if detected_type and detected_type != content_type:
                raise StorageError(
                    f"Content type mismatch: provided '{content_type}', "
                    f"detected '{detected_type}'"
                )
            return content_type
        elif detected_type:
            return detected_type
        else:
            return "application/octet-stream"

    def upload_file(
        self,
        file_data: BinaryIO,
        filename: str,
        content_type: Optional[str] = None,
        metadata: Optional[Dict[str, str]] = None
    ) -> str:
        """Upload a file to S3."""
        s3_key = self._generate_s3_key(filename)
        validated_content_type = self._validate_content_type(file_data, content_type)
        
        extra_args = {
            'ContentType': validated_content_type,
        }
        
        if metadata:
            # S3 metadata keys need to start with 'x-amz-meta-'
            s3_metadata = {f'x-amz-meta-{k}': v for k, v in metadata.items()}
            extra_args['Metadata'] = s3_metadata
        
        try:
            self.s3_client.upload_fileobj(
                Fileobj=file_data,
                Bucket=self.bucket_name,
                Key=s3_key,
                ExtraArgs=extra_args
            )
            
            return f"s3://{self.bucket_name}/{s3_key}"
        except ClientError as e:
            raise StorageError(f"Failed to upload to S3: {str(e)}")

    def download_file(self, storage_path: str) -> BinaryIO:
        """Download a file from S3."""
        # Parse S3 URL
        if storage_path.startswith('s3://'):
            parts = storage_path[5:].split('/', 1)
            if len(parts) != 2:
                raise StorageError(f"Invalid S3 path: {storage_path}")
            bucket = parts[0]
            key = parts[1]
        else:
            # Assume it's just a key
            bucket = self.bucket_name
            key = storage_path
        
        if bucket != self.bucket_name:
            raise StorageError(f"Bucket mismatch: expected {self.bucket_name}, got {bucket}")
        
        try:
            import io
            buffer = io.BytesIO()
            self.s3_client.download_fileobj(bucket, key, buffer)
            buffer.seek(0)
            return buffer
        except ClientError as e:
            raise StorageError(f"Failed to download from S3: {str(e)}")

    def delete_file(self, storage_path: str) -> bool:
        """Delete a file from S3."""
        # Parse S3 URL
        if storage_path.startswith('s3://'):
            parts = storage_path[5:].split('/', 1)
            if len(parts) != 2:
                return False
            bucket = parts[0]
            key = parts[1]
        else:
            bucket = self.bucket_name
            key = storage_path
        
        if bucket != self.bucket_name:
            return False
        
        try:
            self.s3_client.delete_object(Bucket=bucket, Key=key)
            return True
        except ClientError:
            return False

    def generate_presigned_url(self, storage_path: str, expires_in: int = 3600) -> Optional[str]:
        """Generate presigned URL for S3 object."""
        # Parse S3 URL
        if storage_path.startswith('s3://'):
            parts = storage_path[5:].split('/', 1)
            if len(parts) != 2:
                return None
            bucket = parts[0]
            key = parts[1]
        else:
            bucket = self.bucket_name
            key = storage_path
        
        try:
            url = self.s3_client.generate_presigned_url(
                'get_object',
                Params={'Bucket': bucket, 'Key': key},
                ExpiresIn=expires_in
            )
            return url
        except ClientError:
            return None

    def get_file_metadata(self, storage_path: str) -> Dict[str, Any]:
        """Get metadata for an S3 object."""
        # Parse S3 URL
        if storage_path.startswith('s3://'):
            parts = storage_path[5:].split('/', 1)
            if len(parts) != 2:
                raise StorageError(f"Invalid S3 path: {storage_path}")
            bucket = parts[0]
            key = parts[1]
        else:
            bucket = self.bucket_name
            key = storage_path
        
        try:
            response = self.s3_client.head_object(Bucket=bucket, Key=key)
            
            metadata = {
                'size': response['ContentLength'],
                'content_type': response.get('ContentType', 'application/octet-stream'),
                'last_modified': response['LastModified'].isoformat(),
                'etag': response['ETag'],
                'storage_class': response.get('StorageClass', 'STANDARD'),
            }
            
            # Extract custom metadata
            s3_metadata = response.get('Metadata', {})
            for k, v in s3_metadata.items():
                if k.startswith('x-amz-meta-'):
                    metadata[k[11:]] = v
            
            return metadata
        except ClientError as e:
            raise StorageError(f"Failed to get S3 metadata: {str(e)}")


class StorageClient:
    """Unified storage client that abstracts S3 and local storage."""

    def __init__(self, backend: Optional[StorageBackend] = None):
        """Initialize storage client.

        Args:
            backend: Optional storage backend (auto-detected if None)
        """
        if backend:
            self.backend = backend
        else:
            self.backend = self._create_default_backend()

    def _create_default_backend(self) -> StorageBackend:
        """Create default storage backend based on configuration."""
        if settings.STORAGE_TYPE == 's3':
            if not settings.S3_BUCKET_NAME:
                raise StorageError("S3_BUCKET_NAME must be set when using S3 storage")
            return S3StorageBackend(settings.S3_BUCKET_NAME)
        else:
            # Default to local storage
            base_path = settings.LOCAL_STORAGE_PATH or '/tmp/automation_storage'
            return LocalStorageBackend(base_path)

    def upload_document(
        self,
        file_data: BinaryIO,
        filename: str,
        content_type: Optional[str] = None,
        evidence_record: Optional[EvidenceRecord] = None,
        metadata: Optional[Dict[str, str]] = None
    ) -> Document:
        """Upload a document and create Document record.

        Args:
            file_data: File data as binary stream
            filename: Original filename
            content_type: Optional content type
            evidence_record: Optional associated evidence record
            metadata: Optional metadata

        Returns:
            Document object
        """
        try:
            # Upload to storage
            storage_path = self.backend.upload_file(
                file_data, filename, content_type, metadata
            )
            
            # Get file metadata
            file_metadata = self.backend.get_file_metadata(storage_path)
            
            # Create Document record
            try:
                from src.automation.models.document import Document
                from src.automation.models.evidence import EvidenceRecord
            except ImportError:
                # Create minimal document record
                return {
                    'storage_path': storage_path,
                    'original_filename': filename,
                    'file_size': file_metadata.get('size', 0),
                    'content_type': file_metadata.get('content_type', 'application/octet-stream'),
                    'metadata': file_metadata,
                    'evidence_record_id': evidence_record.id if evidence_record else None,
                    'uploaded_at': datetime.now(),
                }
            else:
                document = Document(
                    storage_path=storage_path,
                    original_filename=filename,
                    file_size=file_metadata.get('size', 0),
                    content_type=file_metadata.get('content_type', 'application/octet-stream'),
                    metadata=file_metadata,
                    evidence_record_id=evidence_record.id if evidence_record else None,
                )
                return document
        
        except Exception as e:
            raise StorageError(f"Failed to upload document: {str(e)}")

    def download_document(self, document: Union[Document, str]) -> BinaryIO:
        """Download a document.

        Args:
            document: Document object or storage path

        Returns:
            File data as binary stream
        """
        if isinstance(document, str):
            storage_path = document
        else:
            storage_path = document.storage_path
        
        return self.backend.download_file(storage_path)

    def delete_document(self, document: Union[Document, str]) -> bool:
        """Delete a document.

        Args:
            document: Document object or storage path

        Returns:
            True if deleted, False otherwise
        """
        if isinstance(document, str):
            storage_path = document
        else:
            storage_path = document.storage_path
        
        return self.backend.delete_file(storage_path)

    def generate_document_url(
        self,
        document: Union[Document, str],
        expires_in: int = 3600
    ) -> Optional[str]:
        """Generate presigned URL for document access.

        Args:
            document: Document object or storage path
            expires_in: Expiry time in seconds

        Returns:
            Presigned URL or None if generation fails
        """
        if isinstance(document, str):
            storage_path = document
        else:
            storage_path = document.storage_path
        
        return self.backend.generate_presigned_url(storage_path, expires_in)

    def get_document_metadata(self, document: Union[Document, str]) -> Dict[str, Any]:
        """Get metadata for a document.

        Args:
            document: Document object or storage path

        Returns:
            Document metadata dictionary
        """
        if isinstance(document, str):
            storage_path = document
        else:
            storage_path = document.storage_path
        
        return self.backend.get_file_metadata(storage_path)


# Singleton instance
_storage_client_instance: Optional[StorageClient] = None

def get_storage_client() -> StorageClient:
    """Get singleton storage client instance."""
    global _storage_client_instance
    if _storage_client_instance is None:
        _storage_client_instance = StorageClient()
    return _storage_client_instance
