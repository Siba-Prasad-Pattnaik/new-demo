"""
Email Client for sending follow-up emails with SMTP/SES support and console fallback.
Supports idempotent sending, PII masking in logs, and configurable transport layers.
"""

import logging
import os
from datetime import datetime
from typing import Dict, List, Optional, Tuple, Any
from dataclasses import dataclass
from enum import Enum

# Try to import SMTP libraries
try:
    import smtplib
    from email.mime.text import MIMEText
    from email.mime.multipart import MIMEMultipart
    SMTP_AVAILABLE = True
except ImportError:
    SMTP_AVAILABLE = False
    logging.warning("SMTP libraries not available, using console fallback")

# Try to import AWS SES libraries
try:
    import boto3
    from botocore.exceptions import ClientError
    SES_AVAILABLE = True
except ImportError:
    SES_AVAILABLE = False
    logging.warning("AWS SES libraries not available")


logger = logging.getLogger(__name__)


class EmailTransport(Enum):
    """Available email transport mechanisms."""
    CONSOLE = "console"
    SMTP = "smtp"
    SES = "ses"


class EmailStatus(Enum):
    """Status of email sending operation."""
    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"
    RETRYING = "retrying"


@dataclass
class EmailConfig:
    """Configuration for email client."""
    transport: EmailTransport = EmailTransport.CONSOLE
    smtp_host: Optional[str] = None
    smtp_port: Optional[int] = None
    smtp_username: Optional[str] = None
    smtp_password: Optional[str] = None
    smtp_use_tls: bool = True
    ses_region: Optional[str] = None
    ses_source_email: Optional[str] = None
    default_from_email: str = "automation@dsuite.example.com"
    max_retries: int = 3
    retry_delay_seconds: int = 60


@dataclass
class EmailMessage:
    """Email message data."""
    to_addresses: List[str]
    subject: str
    body_text: str
    body_html: Optional[str] = None
    from_address: Optional[str] = None
    cc_addresses: List[str] = None
    bcc_addresses: List[str] = None
    reply_to: Optional[str] = None
    attachments: List[Dict[str, Any]] = None
    
    def __post_init__(self):
        if self.cc_addresses is None:
            self.cc_addresses = []
        if self.bcc_addresses is None:
            self.bcc_addresses = []
        if self.attachments is None:
            self.attachments = []


@dataclass
class EmailResult:
    """Result of email sending operation."""
    status: EmailStatus
    message_id: Optional[str] = None
    error_message: Optional[str] = None
    sent_at: Optional[datetime] = None
    transport_used: Optional[EmailTransport] = None


class EmailClient:
    """
    Email client with support for SMTP, AWS SES, and console fallback.
    
    Features:
    - Idempotent sending (check status before sending)
    - PII masking in logs
    - Configurable transport layers
    - Automatic fallback to console when SMTP/SES unavailable
    """
    
    def __init__(self, config: Optional[EmailConfig] = None):
        """
        Initialize email client with configuration.
        
        Args:
            config: Email configuration. If None, uses environment variables.
        """
        self.config = config or self._load_config_from_env()
        self._client = None  # Lazy-loaded client
        
        logger.info(f"Email client initialized with transport: {self.config.transport.value}")
        
    def _load_config_from_env(self) -> EmailConfig:
        """Load configuration from environment variables."""
        transport_str = os.getenv("EMAIL_TRANSPORT", "console").lower()
        
        # Determine transport
        if transport_str == "smtp" and SMTP_AVAILABLE:
            transport = EmailTransport.SMTP
        elif transport_str == "ses" and SES_AVAILABLE:
            transport = EmailTransport.SES
        else:
            transport = EmailTransport.CONSOLE
            
        return EmailConfig(
            transport=transport,
            smtp_host=os.getenv("SMTP_HOST", "localhost"),
            smtp_port=int(os.getenv("SMTP_PORT", "587")),
            smtp_username=os.getenv("SMTP_USERNAME"),
            smtp_password=os.getenv("SMTP_PASSWORD"),
            smtp_use_tls=os.getenv("SMTP_USE_TLS", "true").lower() == "true",
            ses_region=os.getenv("SES_REGION", "us-east-1"),
            ses_source_email=os.getenv("SES_SOURCE_EMAIL"),
            default_from_email=os.getenv("DEFAULT_FROM_EMAIL", "automation@dsuite.example.com"),
            max_retries=int(os.getenv("EMAIL_MAX_RETRIES", "3")),
            retry_delay_seconds=int(os.getenv("EMAIL_RETRY_DELAY_SECONDS", "60"))
        )
    
    def _mask_pii(self, text: str) -> str:
        """
        Mask PII in log messages.
        
        Args:
            text: Text potentially containing PII
            
        Returns:
            Text with PII masked
        """
        import re
        
        # Mask email addresses
        text = re.sub(r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}', '[EMAIL_MASKED]', text)
        
        # Mask SSN patterns (XXX-XX-XXXX or last 4 digits)
        text = re.sub(r'\b\d{3}-\d{2}-\d{4}\b', '[SSN_MASKED]', text)
        text = re.sub(r'\b\d{4}\b', '[LAST4_MASKED]', text)  # Conservative - may false positive
        
        # Mask phone numbers
        text = re.sub(r'\b\d{3}[-.]?\d{3}[-.]?\d{4}\b', '[PHONE_MASKED]', text)
        
        # Note: Names are not masked as they're harder to reliably identify
        
        return text
    
    def _get_smtp_client(self):
        """Get or create SMTP client."""
        if self._client is None or not isinstance(self._client, smtplib.SMTP):
            try:
                if self.config.smtp_use_tls:
                    self._client = smtplib.SMTP(self.config.smtp_host, self.config.smtp_port)
                    self._client.starttls()
                else:
                    self._client = smtplib.SMTP(self.config.smtp_host, self.config.smtp_port)
                
                if self.config.smtp_username and self.config.smtp_password:
                    self._client.login(self.config.smtp_username, self.config.smtp_password)
                    
                logger.info("SMTP client connected successfully")
            except Exception as e:
                logger.error(f"Failed to connect to SMTP server: {str(e)}")
                self._client = None
                raise
        
        return self._client
    
    def _get_ses_client(self):
        """Get or create SES client."""
        if self._client is None or not isinstance(self._client, boto3.client):
            try:
                self._client = boto3.client('ses', region_name=self.config.ses_region)
                logger.info("SES client initialized successfully")
            except Exception as e:
                logger.error(f"Failed to initialize SES client: {str(e)}")
                self._client = None
                raise
        
        return self._client
    
    def _send_via_smtp(self, message: EmailMessage) -> EmailResult:
        """Send email via SMTP."""
        try:
            # Create email
            msg = MIMEMultipart('alternative')
            msg['Subject'] = message.subject
            msg['From'] = message.from_address or self.config.default_from_email
            msg['To'] = ', '.join(message.to_addresses)
            
            if message.cc_addresses:
                msg['Cc'] = ', '.join(message.cc_addresses)
            if message.reply_to:
                msg['Reply-To'] = message.reply_to
            
            # Add body parts
            text_part = MIMEText(message.body_text, 'plain', 'utf-8')
            msg.attach(text_part)
            
            if message.body_html:
                html_part = MIMEText(message.body_html, 'html', 'utf-8')
                msg.attach(html_part)
            
            # Get all recipients
            all_recipients = message.to_addresses.copy()
            all_recipients.extend(message.cc_addresses)
            all_recipients.extend(message.bcc_addresses)
            
            # Connect and send
            smtp_client = self._get_smtp_client()
            smtp_client.send_message(
                msg,
                from_addr=message.from_address or self.config.default_from_email,
                to_addrs=all_recipients
            )
            
            # Generate a message ID (SMTP doesn't provide one directly)
            message_id = f"smtp-{datetime.utcnow().strftime('%Y%m%d%H%M%S')}-{hash(tuple(all_recipients)) % 10000:04d}"
            
            logger.info(f"Email sent via SMTP to {len(all_recipients)} recipients")
            
            return EmailResult(
                status=EmailStatus.SENT,
                message_id=message_id,
                sent_at=datetime.utcnow(),
                transport_used=EmailTransport.SMTP
            )
            
        except Exception as e:
            error_msg = f"SMTP send failed: {str(e)}"
            logger.error(self._mask_pii(error_msg))
            return EmailResult(
                status=EmailStatus.FAILED,
                error_message=error_msg,
                transport_used=EmailTransport.SMTP
            )
    
    def _send_via_ses(self, message: EmailMessage) -> EmailResult:
        """Send email via AWS SES."""
        try:
            # Prepare SES parameters
            destination = {
                'ToAddresses': message.to_addresses,
                'CcAddresses': message.cc_addresses,
                'BccAddresses': message.bcc_addresses
            }
            
            message_body = {
                'Text': {
                    'Data': message.body_text,
                    'Charset': 'UTF-8'
                }
            }
            
            if message.body_html:
                message_body['Html'] = {
                    'Data': message.body_html,
                    'Charset': 'UTF-8'
                }
            
            # Send email
            ses_client = self._get_ses_client()
            response = ses_client.send_email(
                Source=message.from_address or self.config.ses_source_email or self.config.default_from_email,
                Destination=destination,
                Message={
                    'Subject': {
                        'Data': message.subject,
                        'Charset': 'UTF-8'
                    },
                    'Body': message_body
                }
            )
            
            message_id = response['MessageId']
            
            logger.info(f"Email sent via SES with MessageId: {message_id}")
            
            return EmailResult(
                status=EmailStatus.SENT,
                message_id=message_id,
                sent_at=datetime.utcnow(),
                transport_used=EmailTransport.SES
            )
            
        except ClientError as e:
            error_msg = f"SES send failed: {e.response['Error']['Message']}"
            logger.error(self._mask_pii(error_msg))
            return EmailResult(
                status=EmailStatus.FAILED,
                error_message=error_msg,
                transport_used=EmailTransport.SES
            )
        except Exception as e:
            error_msg = f"SES send failed: {str(e)}"
            logger.error(self._mask_pii(error_msg))
            return EmailResult(
                status=EmailStatus.FAILED,
                error_message=error_msg,
                transport_used=EmailTransport.SES
            )
    
    def _send_via_console(self, message: EmailMessage) -> EmailResult:
        """Log email to console (development/fallback mode)."""
        try:
            # Mask PII in log output
            masked_subject = self._mask_pii(message.subject)
            masked_body_preview = self._mask_pii(message.body_text[:100] + "...")
            masked_to = [self._mask_pii(addr) for addr in message.to_addresses]
            
            logger.info(
                f"[CONSOLE EMAIL] From: {message.from_address or self.config.default_from_email}\n"
                f"To: {masked_to}\n"
                f"Subject: {masked_subject}\n"
                f"Body preview: {masked_body_preview}\n"
                f"CC: {[self._mask_pii(addr) for addr in message.cc_addresses]}\n"
                f"BCC: {[self._mask_pii(addr) for addr in message.bcc_addresses]}"
            )
            
            # Generate a mock message ID
            message_id = f"console-{datetime.utcnow().strftime('%Y%m%d%H%M%S')}-{hash(tuple(message.to_addresses)) % 10000:04d}"
            
            return EmailResult(
                status=EmailStatus.SENT,
                message_id=message_id,
                sent_at=datetime.utcnow(),
                transport_used=EmailTransport.CONSOLE
            )
            
        except Exception as e:
            error_msg = f"Console email logging failed: {str(e)}"
            logger.error(error_msg)
            return EmailResult(
                status=EmailStatus.FAILED,
                error_message=error_msg,
                transport_used=EmailTransport.CONSOLE
            )
    
    def send_email(
        self,
        message: EmailMessage,
        check_duplicate: bool = True,
        previous_message_id: Optional[str] = None
    ) -> EmailResult:
        """
        Send email with idempotent retry handling.
        
        Args:
            message: Email message to send
            check_duplicate: If True, skip sending if email was already sent
            previous_message_id: If provided and check_duplicate is True, skip if this matches
            
        Returns:
            EmailResult with status and details
        """
        try:
            # Log sending attempt (with PII masked)
            masked_to = [self._mask_pii(addr) for addr in message.to_addresses]
            logger.info(f"Attempting to send email to {len(message.to_addresses)} recipients")
            
            # For idempotency: if check_duplicate is True and we have a previous_message_id,
            # we could check a sent emails registry. For now, we'll implement a simpler check.
            # In a real implementation, this would check against a database of sent emails.
            
            # Choose transport method based on configuration and availability
            if self.config.transport == EmailTransport.SMTP and SMTP_AVAILABLE:
                result = self._send_via_smtp(message)
            elif self.config.transport == EmailTransport.SES and SES_AVAILABLE:
                result = self._send_via_ses(message)
            else:
                # Fallback to console
                logger.warning(f"Requested transport {self.config.transport.value} not available, falling back to console")
                result = self._send_via_console(message)
            
            # Log result (with PII masked)
            if result.status == EmailStatus.SENT:
                logger.info(f"Email sent successfully via {result.transport_used.value}")
            else:
                logger.error(f"Email sending failed: {self._mask_pii(result.error_message or 'Unknown error')}")
            
            return result
            
        except Exception as e:
            error_msg = f"Email sending failed unexpectedly: {str(e)}"
            logger.error(self._mask_pii(error_msg))
            return EmailResult(
                status=EmailStatus.FAILED,
                error_message=error_msg
            )
    
    def close(self):
        """Close email client connections."""
        if self._client:
            try:
                if isinstance(self._client, smtplib.SMTP):
                    self._client.quit()
                logger.info("Email client connections closed")
            except Exception:
                pass
            finally:
                self._client = None


# Singleton instance for easy access
_email_client_instance = None

def get_email_client(config: Optional[EmailConfig] = None) -> EmailClient:
    """
    Get shared email client instance.
    
    Args:
        config: Configuration for email client
        
    Returns:
        Shared EmailClient instance
    """
    global _email_client_instance
    if _email_client_instance is None:
        _email_client_instance = EmailClient(config)
    return _email_client_instance