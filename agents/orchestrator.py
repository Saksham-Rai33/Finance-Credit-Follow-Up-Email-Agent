"""
orchestrator.py — Main LangChain agent orchestrator.
Runs the full pipeline: load → classify → generate → send → audit.

Architecture: Sequential plan-and-execute (not ReAct) since the steps are
deterministic and ordered. Each step is a discrete agent call with validated I/O.
"""
from __future__ import annotations
import logging
from datetime import datetime
from typing import List, Optional, Callable

from utils.config import AUDIT_DB_PATH, DRY_RUN, STAGE_TONE
from utils.models import InvoiceRecord, GeneratedEmail, EscalationFlag, AuditEntry
from utils.audit_db import init_db, log_entry
from agents.data_agent import load_invoices, classify_invoices
from agents.email_agent import generate_email
from agents.email_sender import send_or_simulate

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("orchestrator")


class AgentResult:
    """Holds the result of processing one invoice."""
    def __init__(self, invoice: InvoiceRecord):
        self.invoice = invoice
        self.stage: Optional[int] = None
        self.email: Optional[GeneratedEmail] = None
        self.escalation: Optional[EscalationFlag] = None
        self.send_status: str = "pending"
        self.send_message: str = ""
        self.error: Optional[str] = None

    @property
    def success(self) -> bool:
        return self.error is None

    def to_dict(self) -> dict:
        return {
            "invoice_no": self.invoice.invoice_no,
            "client": self.invoice.client_name,
            "email": self.invoice.contact_email,
            "amount": self.invoice.formatted_amount,
            "days_overdue": self.invoice.days_overdue,
            "stage": str(self.stage) if self.stage else "escalated",
            "subject": self.email.subject if self.email else "— Escalated —",
            "send_status": self.send_status,
            "message": self.send_message,
            "error": self.error or "",
        }


def run_agent(
    filepath: str,
    dry_run: bool = None,
    progress_callback: Optional[Callable[[str, int, int], None]] = None,
) -> dict:
    """
    Main entry point. Runs the full credit follow-up agent pipeline.

    Args:
        filepath: Path to CSV or Excel file with invoice data.
        dry_run: Override DRY_RUN config. None = use config value.
        progress_callback: Optional fn(message, current, total) for UI updates.

    Returns:
        dict with keys: results, errors, summary
    """
    if dry_run is None:
        dry_run = DRY_RUN

    # ── Step 1: Init audit DB ────────────────────────────────────────
    init_db(AUDIT_DB_PATH)

    # ── Step 2: Load & validate data ────────────────────────────────
    logger.info(f"Loading invoice data from: {filepath}")
    records, load_errors = load_invoices(filepath)
    if load_errors:
        for err in load_errors:
            logger.warning(f"Data validation: {err}")

    if not records:
        return {"results": [], "errors": load_errors, "summary": {}}

    # ── Step 3: Classify invoices ────────────────────────────────────
    classified = classify_invoices(records)
    overdue_records: List[tuple[InvoiceRecord, int]] = []

    for stage in [1, 2, 3, 4]:
        for inv in classified["by_stage"][stage]:
            overdue_records.append((inv, stage))
    for inv in classified["escalated"]:
        overdue_records.append((inv, None))  # None = escalation flag

    total = len(overdue_records)
    results: List[AgentResult] = []

    # ── Step 4: Process each overdue invoice ────────────────────────
    for i, (inv, stage) in enumerate(overdue_records):
        result = AgentResult(inv)
        label = f"[{i+1}/{total}] {inv.invoice_no} ({inv.client_name})"

        if progress_callback:
            progress_callback(f"Processing {label}...", i, total)

        # ── 4a: Escalation path ───────────────────────────────────
        if stage is None:
            logger.info(f"{label} → ESCALATED ({inv.days_overdue}d overdue)")
            result.escalation = EscalationFlag(
                invoice_no=inv.invoice_no,
                client_name=inv.client_name,
                contact_email=inv.contact_email,
                amount=inv.amount,
                currency=inv.currency,
                days_overdue=inv.days_overdue,
            )
            result.send_status = "escalated"
            result.send_message = "Flagged for legal/finance manager review. No email sent."
            _audit(inv, stage=None, result=result, dry_run=dry_run)
            results.append(result)
            continue

        # ── 4b: Generate email via LLM ────────────────────────────
        try:
            logger.info(f"{label} → Generating Stage {stage} email ({STAGE_TONE[stage]})")
            email_or_flag = generate_email(inv, stage)

            if isinstance(email_or_flag, EscalationFlag):
                result.escalation = email_or_flag
                result.send_status = "escalated"
                result.send_message = "Escalated by generator."
                _audit(inv, stage=None, result=result, dry_run=dry_run)
                results.append(result)
                continue

            result.stage = stage
            result.email = email_or_flag

        except Exception as e:
            result.error = f"Email generation failed: {e}"
            logger.error(f"{label} → {result.error}")
            _audit(inv, stage=stage, result=result, dry_run=dry_run)
            results.append(result)
            continue

        # ── 4c: Send or simulate ──────────────────────────────────
        try:
            success, message = send_or_simulate(inv, result.email, dry_run=dry_run)
            result.send_status = "dry_run" if dry_run else ("sent" if success else "failed")
            result.send_message = message
            if not success:
                result.error = message
        except Exception as e:
            result.error = f"Send failed: {e}"
            result.send_status = "failed"
            logger.error(f"{label} → {result.error}")

        _audit(inv, stage=stage, result=result, dry_run=dry_run)
        results.append(result)

    if progress_callback:
        progress_callback("Complete!", total, total)

    # ── Step 5: Build summary ────────────────────────────────────────
    summary = {
        "total_processed": total,
        "sent": sum(1 for r in results if r.send_status in ("sent", "dry_run") and not r.escalation),
        "escalated": sum(1 for r in results if r.escalation),
        "failed": sum(1 for r in results if r.send_status == "failed"),
        "dry_run": dry_run,
        "current_invoices": len(classified["current"]),
        "load_errors": load_errors,
    }

    logger.info(f"Agent complete: {summary}")
    return {"results": results, "errors": load_errors, "summary": summary}


def _audit(inv: InvoiceRecord, stage, result: AgentResult, dry_run: bool):
    """Write one entry to the SQLite audit log."""
    try:
        entry = AuditEntry(
            timestamp=datetime.utcnow(),
            invoice_no=inv.invoice_no,
            client_name=inv.client_name,
            contact_email=inv.contact_email,
            amount=inv.amount,
            currency=inv.currency,
            days_overdue=inv.days_overdue,
            stage=stage if stage else "escalated",
            tone=STAGE_TONE.get(stage, "Escalated") if stage else "Escalated",
            subject=result.email.subject if result.email else "— Escalated — No email sent",
            body_preview=result.email.body[:200] if result.email else result.send_message[:200],
            send_status=result.send_status,
            dry_run=dry_run,
            error_message=result.error,
        )
        log_entry(entry, AUDIT_DB_PATH)
    except Exception as e:
        logger.error(f"Audit log failed for {inv.invoice_no}: {e}")
