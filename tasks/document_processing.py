"""
Document processing tasks for OCR, PDF extraction, and image processing.
Integrates pdfplumber, pytesseract, and Pillow for comprehensive document text extraction.
"""
import os
import tempfile
import logging
from typing import Dict, Any, Optional, BinaryIO
from pathlib import Path

try:
    import pdfplumber
except ImportError:
    pdfplumber = None
    
try:
    import pytesseract
    from PIL import Image
except ImportError:
    pytesseract = None
    Image = None

from celery import shared_task
import magic
from datetime import datetime

from src.automation.models.evidence import EvidenceRecord
from src.automation.services.document_service import DocumentService
from src.automation.services.classification_service import ClassificationService
from src.automation.services.extraction_service import ExtractionService
from src.automation.services.validation_service import ValidationService
from integrations.clients.storage_client import get_storage_client

logger = logging.getLogger(__name__)

class DocumentProcessingError(Exception):
    """Exception raised when document processing fails."""
    pass

class UnsupportedDocumentTypeError(DocumentProcessingError):
    """Exception raised for unsupported document types."""
    pass

class OCRError(DocumentProcessingError):
    """Exception raised when OCR fails."""
    pass

def extract_text_from_pdf(file_path: str, evidence_id: int) -> Dict[str, Any]:
    """
    Extract text from PDF using pdfplumber.
    
    Args:
        file_path: Path to the PDF file
        evidence_id: ID of the evidence record for logging
        
    Returns:
        Dictionary with extracted text and metadata
    """
    if pdfplumber is None:
        raise ImportError("pdfplumber is not installed. Please install with: pip install pdfplumber")
    
    try:
        text_chunks = []
        total_pages = 0
        metadata = {}
        
        with pdfplumber.open(file_path) as pdf:
            total_pages = len(pdf.pages)
            metadata = {
                "pages": total_pages,
                "width": pdf.pages[0].width if total_pages > 0 else None,
                "height": pdf.pages[0].height if total_pages > 0 else None,
            }
            
            for page_num, page in enumerate(pdf.pages):
                # Extract text with layout preservation
                text = page.extract_text()
                if text:
                    text_chunks.append({
                        "page": page_num + 1,
                        "text": text.strip(),
                        "bbox": page.bbox if hasattr(page, 'bbox') else None
                    })
                
                # Extract tables if present
                tables = page.extract_tables()
                if tables:
                    for table_num, table in enumerate(tables):
                        text_chunks.append({
                            "page": page_num + 1,
                            "table": table_num + 1,
                            "content": table,
                            "type": "table"
                        })
        
        logger.info(f"Extracted {len(text_chunks)} text chunks from {total_pages} pages for evidence {evidence_id}")
        
        return {
            "text_chunks": text_chunks,
            "metadata": metadata,
            "format": "pdf",
            "success": True
        }
        
    except Exception as e:
        logger.error(f"PDF extraction failed for evidence {evidence_id}: {str(e)}")
        raise DocumentProcessingError(f"PDF extraction failed: {str(e)}")

def extract_text_from_image(file_path: str, evidence_id: int) -> Dict[str, Any]:
    """
    Extract text from image using pytesseract OCR.
    
    Args:
        file_path: Path to the image file
        evidence_id: ID of the evidence record for logging
        
    Returns:
        Dictionary with extracted text and metadata
    """
    if pytesseract is None or Image is None:
        raise ImportError("pytesseract and/or Pillow are not installed. "
                         "Please install with: pip install pytesseract Pillow")
    
    try:
        # Open and preprocess image
        image = Image.open(file_path)
        
        # Basic preprocessing for better OCR
        # Convert to grayscale if not already
        if image.mode != 'L':
            image = image.convert('L')
        
        # Get image metadata
        width, height = image.size
        format = image.format
        
        # Extract text using Tesseract OCR
        text = pytesseract.image_to_string(image)
        
        # Try to get confidence scores
        try:
            data = pytesseract.image_to_data(image, output_type=pytesseract.Output.DICT)
            avg_confidence = 0
            confidences = [int(conf) for conf in data['conf'] if int(conf) > 0]
            if confidences:
                avg_confidence = sum(confidences) / len(confidences)
        except Exception:
            avg_confidence = 0
        
        logger.info(f"OCR extracted {len(text)} characters from image for evidence {evidence_id}, "
                   f"average confidence: {avg_confidence:.1f}%")
        
        return {
            "text": text.strip(),
            "metadata": {
                "width": width,
                "height": height,
                "format": format,
                "confidence": avg_confidence
            },
            "format": "image",
            "success": True
        }
        
    except Exception as e:
        logger.error(f"OCR extraction failed for evidence {evidence_id}: {str(e)}")
        raise OCRError(f"OCR extraction failed: {str(e)}")

def detect_file_type(file_content: bytes) -> Dict[str, Any]:
    """
    Detect file type using magic number detection.
    
    Args:
        file_content: Binary content of the file
        
    Returns:
        Dictionary with detected MIME type and format information
    """
    try:
        mime = magic.from_buffer(file_content, mime=True)
        
        # Map MIME types to our formats
        mime_to_format = {
            'application/pdf': 'pdf',
            'image/jpeg': 'image',
            'image/png': 'image',
            'image/tiff': 'image',
            'image/bmp': 'image',
            'text/plain': 'text',
            'application/vnd.openxmlformats-officedocument.wordprocessingml.document': 'docx',
            'application/msword': 'doc',
        }
        
        file_format = mime_to_format.get(mime, 'unknown')
        
        # Additional checks for specific formats
        if file_format == 'unknown':
            # Check for common file signatures
            signatures = {
                b'%PDF': 'pdf',
                b'\xff\xd8\xff': 'image',  # JPEG
                b'\x89PNG\r\n\x1a\n': 'image',  # PNG
                b'GIF': 'image',  # GIF
            }
            
            for sig, fmt in signatures.items():
                if file_content.startswith(sig):
                    file_format = fmt
                    break
        
        return {
            "mime_type": mime,
            "format": file_format,
            "valid": file_format != 'unknown'
        }
        
    except Exception as e:
        logger.error(f"File type detection failed: {str(e)}")
        return {
            "mime_type": "application/octet-stream",
            "format": "unknown",
            "valid": False
        }

@shared_task(
    bind=True,
    name="tasks.document_processing.process_document",
    max_retries=3,
    default_retry_delay=60,
    queue='document_processing'
)
def process_document(
    self,
    evidence_id: int,
    document_path: str,
    original_filename: str,
    options: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """
    Process a document by extracting text and metadata.
    
    Args:
        evidence_id: ID of the evidence record
        document_path: Path to the document file
        original_filename: Original filename for reference
        options: Processing options dictionary
        
    Returns:
        Dictionary with processing results
    """
    if options is None:
        options = {}
    
    logger.info(f"Starting document processing for evidence {evidence_id}: {original_filename}")
    
    try:
        # Get storage client
        storage_client = get_storage_client()
        
        # Download document from storage
        temp_file = None
        try:
            # Create temporary file
            temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=Path(original_filename).suffix)
            temp_path = temp_file.name
            
            # Download from storage
            file_content = storage_client.download(document_path)
            temp_file.write(file_content)
            temp_file.flush()
            temp_file.close()
            
            # Detect file type
            file_type_info = detect_file_type(file_content)
            
            if not file_type_info['valid']:
                raise UnsupportedDocumentTypeError(
                    f"Unsupported file type: {file_type_info['mime_type']}. "
                    f"Supported types: PDF, images (JPEG, PNG, TIFF, BMP), text."
                )
            
            # Extract text based on file type
            if file_type_info['format'] == 'pdf':
                extraction_result = extract_text_from_pdf(temp_path, evidence_id)
            elif file_type_info['format'] == 'image':
                extraction_result = extract_text_from_image(temp_path, evidence_id)
            elif file_type_info['format'] == 'text':
                # Read text file directly
                with open(temp_path, 'r', encoding='utf-8', errors='ignore') as f:
                    text_content = f.read()
                extraction_result = {
                    "text": text_content.strip(),
                    "metadata": {"format": "text"},
                    "format": "text",
                    "success": True
                }
            else:
                raise UnsupportedDocumentTypeError(
                    f"Unsupported format: {file_type_info['format']}. "
                    f"Only PDF, images, and text files are supported."
                )
            
            # Update evidence record with processing status
            try:
                from src.automation.db.session import SessionLocal
                db = SessionLocal()
                try:
                    evidence = db.query(EvidenceRecord).filter(EvidenceRecord.id == evidence_id).first()
                    if evidence:
                        evidence.processing_status = 'processing'
                        evidence.metadata = {
                            **evidence.metadata,
                            "file_type": file_type_info,
                            "processing_started_at": datetime.utcnow().isoformat()
                        }
                        db.commit()
                        logger.info(f"Updated processing status for evidence {evidence_id}")
                finally:
                    db.close()
            except Exception as db_error:
                logger.warning(f"Could not update evidence record {evidence_id}: {str(db_error)}")
                # Continue processing even if DB update fails
            
            # Store extracted text
            extracted_text = ""
            if file_type_info['format'] == 'pdf':
                # Combine text chunks
                text_chunks = extraction_result.get('text_chunks', [])
                text_parts = []
                for chunk in text_chunks:
                    if 'text' in chunk:
                        text_parts.append(chunk['text'])
                extracted_text = "\n\n".join(text_parts)
            else:
                extracted_text = extraction_result.get('text', '')
            
            result = {
                "evidence_id": evidence_id,
                "success": True,
                "file_type": file_type_info,
                "extraction_result": extraction_result,
                "extracted_text": extracted_text,
                "original_filename": original_filename,
                "processing_options": options
            }
            
            logger.info(f"Document processing completed for evidence {evidence_id}: "
                       f"{len(extracted_text)} characters extracted")
            
            return result
            
        finally:
            # Clean up temporary file
            if temp_file and os.path.exists(temp_path):
                try:
                    os.unlink(temp_path)
                except Exception as e:
                    logger.warning(f"Failed to delete temporary file {temp_path}: {str(e)}")
    
    except UnsupportedDocumentTypeError as e:
        logger.error(f"Unsupported document type for evidence {evidence_id}: {str(e)}")
        
        # Update evidence record with failure status
        try:
            from src.automation.db.session import SessionLocal
            db = SessionLocal()
            try:
                evidence = db.query(EvidenceRecord).filter(EvidenceRecord.id == evidence_id).first()
                if evidence:
                    evidence.processing_status = 'failed'
                    evidence.metadata = {
                        **evidence.metadata,
                        "error": str(e),
                        "failed_at": datetime.utcnow().isoformat()
                    }
                    db.commit()
            finally:
                db.close()
        except Exception as db_error:
            logger.warning(f"Could not update evidence record {evidence_id}: {str(db_error)}")
        
        raise
    
    except Exception as e:
        logger.error(f"Document processing failed for evidence {evidence_id}: {str(e)}")
        
        # Update evidence record with failure status
        try:
            from src.automation.db.session import SessionLocal
            db = SessionLocal()
            try:
                evidence = db.query(EvidenceRecord).filter(EvidenceRecord.id == evidence_id).first()
                if evidence:
                    evidence.processing_status = 'failed'
                    evidence.metadata = {
                        **evidence.metadata,
                        "error": str(e),
                        "failed_at": datetime.utcnow().isoformat()
                    }
                    db.commit()
            finally:
                db.close()
        except Exception as db_error:
            logger.warning(f"Could not update evidence record {evidence_id}: {str(db_error)}")
        
        # Retry with exponential backoff
        retry_count = self.request.retries
        if retry_count < self.max_retries:
            retry_delay = self.default_retry_delay * (2 ** retry_count)
            logger.info(f"Retrying document processing for evidence {evidence_id} "
                       f"in {retry_delay} seconds (attempt {retry_count + 1})")
            raise self.retry(exc=e, countdown=retry_delay)
        else:
            logger.error(f"Max retries exceeded for evidence {evidence_id}")
            raise DocumentProcessingError(
                f"Document processing failed after {retry_count + 1} attempts: {str(e)}"
            )

def extract_text_from_document(
    file_content: bytes,
    filename: str,
    evidence_id: int = None
) -> Dict[str, Any]:
    """
    Extract text from document content (for synchronous processing).
    
    Args:
        file_content: Binary content of the document
        filename: Original filename for type detection
        evidence_id: Optional evidence ID for logging
        
    Returns:
        Dictionary with extracted text and metadata
    """
    logger.info(f"Starting synchronous document extraction for {filename}")
    
    try:
        # Create temporary file
        with tempfile.NamedTemporaryFile(delete=False, suffix=Path(filename).suffix) as temp_file:
            temp_path = temp_file.name
            temp_file.write(file_content)
            temp_file.flush()
        
        try:
            # Detect file type
            file_type_info = detect_file_type(file_content)
            
            if not file_type_info['valid']:
                raise UnsupportedDocumentTypeError(
                    f"Unsupported file type: {file_type_info['mime_type']}"
                )
            
            # Extract text based on file type
            if file_type_info['format'] == 'pdf':
                extraction_result = extract_text_from_pdf(temp_path, evidence_id or 0)
                # Combine text chunks
                text_chunks = extraction_result.get('text_chunks', [])
                text_parts = []
                for chunk in text_chunks:
                    if 'text' in chunk:
                        text_parts.append(chunk['text'])
                extracted_text = "\n\n".join(text_parts)
            elif file_type_info['format'] == 'image':
                extraction_result = extract_text_from_image(temp_path, evidence_id or 0)
                extracted_text = extraction_result.get('text', '')
            elif file_type_info['format'] == 'text':
                # Read text file directly
                with open(temp_path, 'r', encoding='utf-8', errors='ignore') as f:
                    extracted_text = f.read().strip()
                extraction_result = {
                    "text": extracted_text,
                    "metadata": {"format": "text"},
                    "format": "text",
                    "success": True
                }
            else:
                raise UnsupportedDocumentTypeError(
                    f"Unsupported format: {file_type_info['format']}"
                )
            
            result = {
                "success": True,
                "file_type": file_type_info,
                "extraction_result": extraction_result,
                "extracted_text": extracted_text,
                "original_filename": filename
            }
            
            logger.info(f"Synchronous extraction completed: {len(extracted_text)} characters")
            
            return result
            
        finally:
            # Clean up temporary file
            if os.path.exists(temp_path):
                try:
                    os.unlink(temp_path)
                except Exception as e:
                    logger.warning(f"Failed to delete temporary file: {str(e)}")
    
    except Exception as e:
        logger.error(f"Synchronous document extraction failed: {str(e)}")
        raise