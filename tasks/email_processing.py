#!/usr/bin/env python3
"""
Email Processing Task for IMAP Polling.

This module handles:
- IMAP polling for incoming emails
- Processing email attachments
- Creating intake records
- Dead-letter handling for unparseable messages
"""

import asyncio
import email
import imaplib
import logging
import json
from datetime import datetime, timedelta
from email.header import decode_header
from email.message import Message
from pathlib import Path
from typing import Optional, Dict, Any, List, Tuple

from sqlalchemy.orm import Session

from core.database import get_db_session
from core.config import settings
from domain.entities.email_thread import EmailThread
from domain.entities.evidence_record import EvidenceRecord
from services.intake_service import IntakeService
from .celery_app import create_celery_app

logger = logging.getLogger(__name__)

# Initialize Celery app
celery_app = create_celery_app()

class EmailProcessingError(Exception):
    """Base exception for email processing errors."""
    pass

class IMAPConnectionError(EmailProcessingError):
    """Failed to connect to IMAP server."""
    pass

class EmailParseError(EmailProcessingError):
    """Failed to parse email content."""
    pass


class EmailProcessor:
    """Process emails from IMAP server."""
    
    def __init__(self):
        self.imap_host = settings.IMAP_HOST
        self.imap_port = settings.IMAP_PORT
        self.imap_username = settings.IMAP_USERNAME
        self.imap_password = settings.IMAP_PASSWORD
        self.imap_ssl = settings.IMAP_SSL
        self.dead_letter_dir = Path(settings.DEAD_LETTER_DIR)
        
        # Ensure dead letter directory exists
        self.dead_letter_dir.mkdir(parents=True, exist_ok=True)
        
    def connect_imap(self) -> imaplib.IMAP4_SSL:
        """Connect to IMAP server."""
        try:
            if self.imap_ssl:
                imap = imaplib.IMAP4_SSL(self.imap_host, self.imap_port)
            else:
                imap = imaplib.IMAP4(self.imap_host, self.imap_port)
            
            imap.login(self.imap_username, self.imap_password)
            logger.info(f"Connected to IMAP server at {self.imap_host}:{self.imap_port}")
            return imap
        except Exception as e:
            logger.error(f"Failed to connect to IMAP server: {e}")
            raise IMAPConnectionError(f"IMAP connection failed: {e}")
    
    def fetch_unread_emails(self, imap: imaplib.IMAP4_SSL) -> List[str]:
        """Fetch unread email IDs from IMAP server."""
        try:
            # Select inbox
            imap.select("INBOX")
            
            # Search for unread messages
            status, messages = imap.search(None, 'UNSEEN')
            if status != 'OK':
                logger.warning("Failed to search for unread emails")
                return []
            
            email_ids = messages[0].split()
            logger.info(f"Found {len(email_ids)} unread emails")
            return email_ids
        except Exception as e:
            logger.error(f"Failed to fetch unread emails: {e}")
            return []
    
    def parse_email(self, email_data: bytes) -> Dict[str, Any]:
        """Parse email data into structured format."""
        try:
            msg = email.message_from_bytes(email_data)
            
            # Decode subject
            subject_header = decode_header(msg.get('Subject', ''))
            subject = ''
            for content, encoding in subject_header:
                if isinstance(content, bytes):
                    try:
                        subject += content.decode(encoding or 'utf-8', errors='ignore')
                    except:
                        subject += content.decode('utf-8', errors='ignore')
                else:
                    subject += str(content)
            
            # Get sender
            from_header = decode_header(msg.get('From', ''))
            sender = ''
            for content, encoding in from_header:
                if isinstance(content, bytes):
                    try:
                        sender += content.decode(encoding or 'utf-8', errors='ignore')
                    except:
                        sender += content.decode('utf-8', errors='ignore')
                else:
                    sender += str(content)
            
            # Get date
            date_str = msg.get('Date', '')
            
            # Parse email body
            body = self._extract_body(msg)
            
            # Extract attachments
            attachments = self._extract_attachments(msg)
            
            return {
                'subject': subject.strip(),
                'sender': sender.strip(),
                'date': date_str,
                'body': body,
                'attachments': attachments,
                'raw_message': email_data.decode('utf-8', errors='ignore'),
                'message_id': msg.get('Message-ID', ''),
                'in_reply_to': msg.get('In-Reply-To', ''),
                'references': msg.get('References', '')
            }
        except Exception as e:
            logger.error(f"Failed to parse email: {e}")
            raise EmailParseError(f"Email parsing failed: {e}")
    
    def _extract_body(self, msg: Message) -> str:
        """Extract body from email message."""
        body = ""
        
        if msg.is_multipart():
            for part in msg.walk():
                content_type = part.get_content_type()
                content_disposition = str(part.get("Content-Disposition"))
                
                # Skip attachments
                if "attachment" in content_disposition:
                    continue
                
                # Extract text content
                if content_type == "text/plain":
                    try:
                        payload = part.get_payload(decode=True)
                        if payload:
                            charset = part.get_content_charset() or 'utf-8'
                            body += payload.decode(charset, errors='ignore')
                    except:
                        continue
                elif content_type == "text/html":
                    try:
                        payload = part.get_payload(decode=True)
                        if payload:
                            charset = part.get_content_charset() or 'utf-8'
                            # Could extract text from HTML here if needed
                            pass
                    except:
                        continue
        else:
            # Not multipart, just get the payload
            content_type = msg.get_content_type()
            if content_type == "text/plain":
                try:
                    payload = msg.get_payload(decode=True)
                    if payload:
                        charset = msg.get_content_charset() or 'utf-8'
                        body = payload.decode(charset, errors='ignore')
                except:
                    body = msg.get_payload()
        
        return body
    
    def _extract_attachments(self, msg: Message) -> List[Dict[str, Any]]:
        """Extract attachments from email message."""
        attachments = []
        
        if msg.is_multipart():
            for part in msg.walk():
                content_disposition = str(part.get("Content-Disposition", ""))
                
                if "attachment" in content_disposition.lower():
                    filename = part.get_filename()
                    if filename:
                        # Decode filename
                        filename_header = decode_header(filename)
                        decoded_filename = ''
                        for content, encoding in filename_header:
                            if isinstance(content, bytes):
                                try:
                                    decoded_filename += content.decode(encoding or 'utf-8', errors='ignore')
                                except:
                                    decoded_filename += content.decode('utf-8', errors='ignore')
                            else:
                                decoded_filename += str(content)
                        
                        try:
                            payload = part.get_payload(decode=True)
                            content_type = part.get_content_type()
                            attachments.append({
                                'filename': decoded_filename.strip(),
                                'content_type': content_type,
                                'data': payload,
                                'size': len(payload) if payload else 0
                            })
                        except Exception as e:
                            logger.warning(f"Failed to decode attachment {filename}: {e}")
        
        return attachments
    
    def save_dead_letter(self, email_data: bytes, error: str) -> str:
        """Save unparseable email to dead-letter directory."""
        try:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"dead_letter_{timestamp}.eml"
            filepath = self.dead_letter_dir / filename
            
            # Save raw email
            with open(filepath, 'wb') as f:
                f.write(email_data)
            
            # Save metadata
            metadata = {
                'filename': filename,
                'timestamp': timestamp,
                'error': error,
                'size': len(email_data)
            }
            
            metadata_path = self.dead_letter_dir / f"{filename}.meta.json"
            with open(metadata_path, 'w') as f:
                json.dump(metadata, f, indent=2)
            
            logger.warning(f"Saved dead-letter email to {filepath}")
            return str(filepath)
        except Exception as e:
            logger.error(f"Failed to save dead-letter email: {e}")
            return ""
    
    def process_email(self, email_id: str) -> Optional[Dict[str, Any]]:
        """Process a single email and create intake record."""
        imap = None
        db: Session = next(get_db_session())
        
        try:
            # Connect to IMAP
            imap = self.connect_imap()
            
            # Fetch email
            imap.select("INBOX")
            status, msg_data = imap.fetch(email_id, '(RFC822)')
            
            if status != 'OK':
                logger.error(f"Failed to fetch email {email_id}")
                return None
            
            email_body = msg_data[0][1]
            
            try:
                # Parse email
                parsed_email = self.parse_email(email_body)
                
                # Create intake record via intake service
                intake_service = IntakeService(db)
                
                # Generate reference number (format: REF-YYYY-NNNNNN)
                current_year = datetime.now().year
                reference_number = intake_service.generate_reference_number()
                
                # Create email thread
                email_thread = EmailThread(
                    reference_number=reference_number,
                    email_message_id=parsed_email['message_id'],
                    sender_email=parsed_email['sender'],
                    subject=parsed_email['subject'],
                    received_at=datetime.now(),
                    raw_message=parsed_email['raw_message'],
                    in_reply_to=parsed_email['in_reply_to'],
                    references=parsed_email['references']
                )
                
                db.add(email_thread)
                db.flush()
                
                # Create evidence records for attachments
                evidence_records = []
                for attachment in parsed_email['attachments']:
                    evidence_record = EvidenceRecord(
                        reference_number=reference_number,
                        file_name=attachment['filename'],
                        file_size=attachment['size'],
                        mime_type=attachment['content_type'],
                        source_type='email',
                        source_id=email_thread.id,
                        received_at=datetime.now()
                    )
                    db.add(evidence_record)
                    evidence_records.append(evidence_record)
                
                db.flush()
                
                # Trigger document pipeline
                # This would be implemented in a separate service
                # document_pipeline_service.process_evidence(evidence_records)
                
                # Mark email as processed (delete or move to processed folder)
                imap.store(email_id, '+FLAGS', '\\Seen')
                imap.store(email_id, '+FLAGS', '\\Deleted')
                
                # Commit transaction
                db.commit()
                
                result = {
                    'email_id': email_id,
                    'reference_number': reference_number,
                    'email_thread_id': email_thread.id,
                    'subject': parsed_email['subject'],
                    'sender': parsed_email['sender'],
                    'attachments_count': len(evidence_records),
                    'processed_at': datetime.now().isoformat()
                }
                
                logger.info(f"Successfully processed email {email_id} -> {reference_number}")
                return result
                
            except EmailParseError as e:
                # Save to dead-letter directory
                filepath = self.save_dead_letter(email_body, str(e))
                
                # Mark email as seen but not deleted (keep in inbox for manual review)
                imap.store(email_id, '+FLAGS', '\\Seen')
                
                logger.error(f"Failed to parse email {email_id}, saved to dead-letter: {filepath}")
                return None
                
        except Exception as e:
            logger.error(f"Failed to process email {email_id}: {e}")
            if db:
                db.rollback()
            return None
            
        finally:
            if imap:
                try:
                    imap.close()
                    imap.logout()
                except:
                    pass
    
    def poll_emails(self) -> Dict[str, Any]:
        """Poll IMAP server for new emails and process them."""
        imap = None
        results = {
            'processed': [],
            'failed': [],
            'dead_letters': []
        }
        
        try:
            imap = self.connect_imap()
            
            # Fetch unread emails
            email_ids = self.fetch_unread_emails(imap)
            
            for email_id in email_ids:
                result = self.process_email(email_id)
                if result:
                    results['processed'].append(result)
                else:
                    results['failed'].append(email_id)
            
            # Expunge deleted messages
            if imap:
                imap.expunge()
            
            logger.info(f"Email polling completed: {len(results['processed'])} processed, "
                       f"{len(results['failed'])} failed")
            
            return results
            
        except Exception as e:
            logger.error(f"Email polling failed: {e}")
            raise
            
        finally:
            if imap:
                try:
                    imap.close()
                    imap.logout()
                except:
                    pass


@celery_app.task(name="tasks.email_processing.poll_emails")
def poll_emails_task() -> Dict[str, Any]:
    """Celery task to poll emails."""
    processor = EmailProcessor()
    return processor.poll_emails()


@celery_app.task(name="tasks.email_processing.process_single_email")
def process_single_email_task(email_id: str) -> Optional[Dict[str, Any]]:
    """Celery task to process a single email."""
    processor = EmailProcessor()
    return processor.process_email(email_id)


# Main function for manual testing
def main():
    """Main function for testing email processing."""
    import sys
    
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    processor = EmailProcessor()
    
    if len(sys.argv) > 1 and sys.argv[1] == '--test':
        # Test mode: process a specific email
        if len(sys.argv) > 2:
            email_id = sys.argv[2]
            print(f"Processing email {email_id}...")
            result = processor.process_email(email_id)
            print(f"Result: {result}")
        else:
            print("Usage: python email_processing.py --test <email_id>")
    else:
        # Normal mode: poll emails
        print("Starting email polling...")
        results = processor.poll_emails()
        print(f"Polling results: {results}")


if __name__ == "__main__":
    main()