"""
config.py — Centralised configuration loader.
Reads from .env via python-dotenv. No secrets are hardcoded here.
"""
import os
from dotenv import load_dotenv

load_dotenv()

# ── LLM ──────────────────────────────────────────────────────────────
OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "")
LLM_MODEL: str = "gpt-4o"   # GPT-4o — best cost/quality balance for structured output

# ── Company ───────────────────────────────────────────────────────────
COMPANY_NAME: str = os.getenv("COMPANY_NAME", "Stellar Solutions Pvt. Ltd.")
PAYMENT_PORTAL: str = os.getenv("PAYMENT_PORTAL", "https://pay.yourcompany.com/invoice")
FINANCE_MANAGER_EMAIL: str = os.getenv("FINANCE_MANAGER_EMAIL", "manager@yourcompany.com")

# ── Email ─────────────────────────────────────────────────────────────
SMTP_HOST: str = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT: int = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER: str = os.getenv("SMTP_USER", "")
SMTP_PASSWORD: str = os.getenv("SMTP_PASSWORD", "")
EMAIL_FROM: str = os.getenv("EMAIL_FROM", SMTP_USER)
EMAIL_FROM_NAME: str = os.getenv("EMAIL_FROM_NAME", f"Finance Team, {COMPANY_NAME}")

# ── Agent ─────────────────────────────────────────────────────────────
DRY_RUN: bool = os.getenv("DRY_RUN", "true").lower() == "true"

# ── Audit DB ──────────────────────────────────────────────────────────
AUDIT_DB_PATH: str = os.getenv("AUDIT_DB_PATH", "logs/audit.db")

# ── Escalation thresholds (days overdue) ──────────────────────────────
STAGE_THRESHOLDS = {
    1: (1, 7),
    2: (8, 14),
    3: (15, 21),
    4: (22, 30),
}
ESCALATION_THRESHOLD = 30  # beyond this → flag for legal, no email

STAGE_TONE = {
    1: "Warm and Friendly",
    2: "Polite but Firm",
    3: "Formal and Serious",
    4: "Stern and Urgent",
}

STAGE_CTA = {
    1: "pay using the payment link provided below",
    2: "confirm the payment date by replying to this email",
    3: "respond within 48 hours or contact us immediately",
    4: "remit payment immediately or call our finance helpline",
}
