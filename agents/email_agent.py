"""
email_agent.py — LangChain-powered email generation agent.
Uses GPT-4o (OpenAI) with structured Pydantic output to prevent
hallucination and ensure all required fields are populated.

Security mitigations:
- Input sanitisation before injection into prompt
- Structured JSON output with Pydantic validation
- No raw user-supplied strings passed unescaped into system prompt
"""
from __future__ import annotations
import json
import re
from typing import Union

from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import ValidationError

from utils.config import (
    OPENAI_API_KEY, LLM_MODEL, COMPANY_NAME, PAYMENT_PORTAL,
    STAGE_TONE, STAGE_CTA, ESCALATION_THRESHOLD,
)
from utils.models import InvoiceRecord, GeneratedEmail, EscalationFlag


def _sanitize_text(value: str, max_len: int = 300) -> str:
    """
    Strip characters that could alter prompt structure.
    Removes backticks, angle brackets, and control characters.
    """
    cleaned = re.sub(r"[`<>{}\[\]\\]", "", value)
    cleaned = re.sub(r"[\x00-\x1f\x7f]", "", cleaned)
    return cleaned[:max_len].strip()


def _build_system_prompt() -> str:
    return f"""You are a professional finance email writer for {COMPANY_NAME}.
Your task is to generate a follow-up payment reminder email.

STRICT RULES:
1. You MUST respond ONLY with a valid JSON object — no preamble, no markdown fences, no extra text.
2. All fields in the JSON must be populated from the invoice data provided.
3. Do NOT invent invoice numbers, amounts, dates, or client names.
4. Do NOT generate generic emails — every email must reference the specific invoice details.
5. Keep the body professional, clear, and appropriately toned for the stage.
6. The body must be plain text (no HTML, no markdown).

JSON schema:
{{
  "subject": "<email subject line>",
  "body": "<full email body as plain text>",
  "stage": <integer 1-4>,
  "tone": "<tone description>"
}}"""


def generate_email(
    invoice: InvoiceRecord,
    stage: int,
) -> Union[GeneratedEmail, EscalationFlag]:
    """
    Generate a follow-up email for an overdue invoice.
    Returns GeneratedEmail on success, EscalationFlag if >30 days overdue.
    """
    if invoice.days_overdue > ESCALATION_THRESHOLD:
        return EscalationFlag(
            invoice_no=invoice.invoice_no,
            client_name=invoice.client_name,
            contact_email=invoice.contact_email,
            amount=invoice.amount,
            currency=invoice.currency,
            days_overdue=invoice.days_overdue,
        )

    tone = STAGE_TONE[stage]
    cta = STAGE_CTA[stage]
    payment_link = f"{PAYMENT_PORTAL}/{invoice.invoice_no}"

    # Sanitize all dynamic values before injecting into prompt
    safe_contact = _sanitize_text(invoice.contact_person)
    safe_client = _sanitize_text(invoice.client_name)
    safe_inv = _sanitize_text(invoice.invoice_no)
    safe_amount = invoice.formatted_amount
    safe_due = str(invoice.due_date)
    safe_days = str(invoice.days_overdue)
    safe_company = _sanitize_text(COMPANY_NAME)

    user_prompt = f"""Generate a Stage {stage} follow-up email with the following details:

Invoice details (use ALL of these exactly as provided):
- Contact person: {safe_contact}
- Client company: {safe_client}
- Invoice number: {safe_inv}
- Amount due: {safe_amount}
- Original due date: {safe_due}
- Days overdue: {safe_days} days
- Required tone: {tone}
- Call to action: {cta}
- Payment link: {payment_link}
- Sending company: {safe_company}

Sign off as: Finance Team, {safe_company}
Contact for queries: finance@yourcompany.com | +91-9800000000"""

    llm = ChatOpenAI(
        model=LLM_MODEL,
        openai_api_key=OPENAI_API_KEY,
        temperature=0.3,  # low temp for consistent professional output
        max_tokens=1000,
    )

    messages = [
        SystemMessage(content=_build_system_prompt()),
        HumanMessage(content=user_prompt),
    ]

    response = llm.invoke(messages)
    raw = response.content.strip()

    # Strip any accidental markdown fences
    raw = re.sub(r"^```(?:json)?\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw)

    try:
        data = json.loads(raw)
        email = GeneratedEmail(
            subject=data["subject"],
            body=data["body"],
            stage=stage,
            tone=data.get("tone", tone),
        )
        return email
    except (json.JSONDecodeError, KeyError, ValidationError) as e:
        raise ValueError(f"LLM returned invalid structured output for {invoice.invoice_no}: {e}\nRaw: {raw[:300]}")
