"""
email_sender.py — Handles actual email dispatch via SMTP or dry-run logging.

Security:
- Credentials loaded from environment only (never hardcoded)
- TLS enforced (STARTTLS on port 587)
- Dry-run mode logs instead of sending — safe for testing
- SPF/DKIM/DMARC note: configure at DNS level for your sending domain
"""
from __future__ import annotations
import smtplib
import logging
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

from utils.config import (
    SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD,
    EMAIL_FROM, EMAIL_FROM_NAME, DRY_RUN,
)
from utils.models import GeneratedEmail, InvoiceRecord

logger = logging.getLogger(__name__)


def send_or_simulate(
    invoice: InvoiceRecord,
    email: GeneratedEmail,
    dry_run: bool = None,
) -> tuple[bool, str]:
    """
    Send email via SMTP, or simulate if dry_run=True.
    Returns (success: bool, message: str).
    """
    if dry_run is None:
        dry_run = DRY_RUN

    if dry_run:
        return _dry_run_log(invoice, email)
    else:
        return _smtp_send(invoice, email)


def _dry_run_log(invoice: InvoiceRecord, email: GeneratedEmail) -> tuple[bool, str]:
    """Simulate sending — write to a log file instead."""
    log_dir = Path("logs/dry_run_emails")
    log_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    filename = log_dir / f"{ts}_{invoice.invoice_no}_stage{email.stage}.txt"

    content = f"""DRY RUN — Email NOT sent
{'='*60}
Timestamp : {datetime.utcnow().isoformat()} UTC
To        : {invoice.contact_person} <{invoice.contact_email}>
From      : {EMAIL_FROM_NAME} <{EMAIL_FROM}>
Stage     : {email.stage}
Tone      : {email.tone}
Subject   : {email.subject}
{'='*60}

{email.body}
"""
    filename.write_text(content, encoding="utf-8")
    msg = f"[DRY RUN] Email logged to {filename}"
    logger.info(msg)
    return True, msg


def _smtp_send(invoice: InvoiceRecord, email: GeneratedEmail) -> tuple[bool, str]:
    """Send real email via SMTP with STARTTLS."""
    if not SMTP_USER or not SMTP_PASSWORD:
        return False, "SMTP credentials not configured. Set SMTP_USER and SMTP_PASSWORD in .env"

    msg = MIMEMultipart("alternative")
    msg["Subject"] = email.subject
    msg["From"] = f"{EMAIL_FROM_NAME} <{EMAIL_FROM}>"
    msg["To"] = f"{invoice.contact_person} <{invoice.contact_email}>"
    msg["X-Mailer"] = "Finance Credit Follow-Up Agent"

    # Plain text only — avoids HTML rendering issues and reduces spoofing risk
    msg.attach(MIMEText(email.body, "plain", "utf-8"))

    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=10) as server:
            server.ehlo()
            server.starttls()   # Enforce TLS — never send credentials over plain connection
            server.ehlo()
            server.login(SMTP_USER, SMTP_PASSWORD)
            server.sendmail(EMAIL_FROM, [invoice.contact_email], msg.as_string())
        success_msg = f"Email sent to {invoice.contact_email} (Stage {email.stage})"
        logger.info(success_msg)
        return True, success_msg
    except smtplib.SMTPAuthenticationError:
        err = "SMTP authentication failed — check SMTP_USER and SMTP_PASSWORD"
        logger.error(err)
        return False, err
    except smtplib.SMTPRecipientsRefused:
        err = f"Recipient refused: {invoice.contact_email}"
        logger.error(err)
        return False, err
    except Exception as e:
        err = f"SMTP error: {e}"
        logger.error(err)
        return False, err
