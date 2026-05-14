"""
models.py — Pydantic data models for type-safe, validated data throughout the agent.
Structured output prevents hallucination slipping through as raw strings.
"""
from __future__ import annotations
from datetime import date, datetime
from typing import Literal, Optional
from pydantic import BaseModel, EmailStr, Field, field_validator


class InvoiceRecord(BaseModel):
    """Represents one row from the CSV / data source."""
    invoice_no: str = Field(..., min_length=1, max_length=50)
    client_name: str = Field(..., min_length=1, max_length=200)
    contact_person: str = Field(..., min_length=1, max_length=200)
    contact_email: str = Field(..., min_length=5, max_length=254)
    amount: float = Field(..., gt=0)
    currency: str = Field(default="INR", max_length=5)
    due_date: date
    follow_up_count: int = Field(default=0, ge=0)

    @field_validator("invoice_no")
    @classmethod
    def sanitize_invoice_no(cls, v: str) -> str:
        """Strip any characters that could be used for prompt injection."""
        import re
        cleaned = re.sub(r"[^\w\-]", "", v)
        if not cleaned:
            raise ValueError("invoice_no contains no valid characters")
        return cleaned

    @field_validator("contact_email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        import re
        pattern = r"^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$"
        if not re.match(pattern, v):
            raise ValueError(f"Invalid email: {v}")
        return v.lower()

    @property
    def days_overdue(self) -> int:
        delta = date.today() - self.due_date
        return max(0, delta.days)

    @property
    def formatted_amount(self) -> str:
        symbol = "₹" if self.currency == "INR" else self.currency + " "
        return f"{symbol}{self.amount:,.0f}"


class GeneratedEmail(BaseModel):
    """Structured output from the LLM email generator."""
    subject: str = Field(..., min_length=5, max_length=300)
    body: str = Field(..., min_length=50, max_length=3000)
    stage: int = Field(..., ge=1, le=4)
    tone: str


class EscalationFlag(BaseModel):
    """Raised when invoice exceeds 30 days overdue."""
    invoice_no: str
    client_name: str
    contact_email: str
    amount: float
    currency: str
    days_overdue: int
    reason: str = "Exceeded 30-day overdue threshold — requires legal/finance review"


class AuditEntry(BaseModel):
    """One row written to the SQLite audit log."""
    id: Optional[int] = None
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    invoice_no: str
    client_name: str
    contact_email: str
    amount: float
    currency: str
    days_overdue: int
    stage: Literal[1, 2, 3, 4, "escalated"]
    tone: str
    subject: str
    body_preview: str          # first 200 chars only — no full PII body in logs
    send_status: Literal["sent", "dry_run", "escalated", "failed"]
    dry_run: bool
    error_message: Optional[str] = None
