# 💼 Finance Credit Follow-Up Email Agent

An AI-powered payment reminder engine that automatically generates and sends (or simulates) escalating follow-up emails for overdue invoices. Built with **LangChain + GPT-4o (OpenAI) + Streamlit**.

---

## Project Overview

Finance teams spend significant time chasing overdue payments. Manual follow-ups are inconsistent in tone and timing. This agent automates the full workflow:

1. Reads invoice data from CSV / Excel
2. Classifies each invoice by days overdue → assigns escalation stage (1–4)
3. Generates a personalised, professionally-toned email via Claude AI
4. Sends via SMTP **or** logs in dry-run mode
5. Flags 30d+ invoices for legal/finance review — no auto email
6. Logs every action to a SQLite audit trail

---

## Agent Architecture

```
┌─────────────────────────────────────────────────────────┐
│                    Streamlit / CLI                       │
└──────────────────────────┬──────────────────────────────┘
                           │
                    ┌──────▼──────┐
                    │ Orchestrator│  ← Plan-and-Execute Agent
                    └──────┬──────┘
          ┌────────────────┼────────────────┐
          │                │                │
   ┌──────▼──────┐  ┌──────▼──────┐  ┌─────▼───────┐
   │ Data Agent  │  │ Email Agent │  │ Send Agent  │
   │ (CSV/Excel) │  │ (LangChain  │  │ (SMTP /     │
   │  + Pydantic │  │  + Claude)  │  │  Dry Run)   │
   └──────┬──────┘  └──────┬──────┘  └─────┬───────┘
          │                │               │
          └────────────────▼───────────────┘
                    ┌──────────────┐
                    │  SQLite      │
                    │  Audit Log   │
                    └──────────────┘
```

**Architecture pattern:** Sequential Plan-and-Execute. Each step is a discrete validated call. Not ReAct — the pipeline is deterministic, so a ReAct loop adds unnecessary overhead without benefit.

---

## Tone Escalation Matrix

| Stage | Trigger         | Tone              | Key Message                          | CTA                     |
|-------|-----------------|-------------------|--------------------------------------|-------------------------|
| 1     | 1–7 days overdue  | Warm & Friendly   | Gentle reminder, assume oversight    | Pay now link            |
| 2     | 8–14 days overdue | Polite but Firm   | Payment still pending                | Confirm payment date    |
| 3     | 15–21 days overdue| Formal & Serious  | Escalating concern, mention impact   | Respond within 48 hrs   |
| 4     | 22–30 days overdue| Stern & Urgent    | Final reminder before escalation     | Pay immediately or call |
| Flag  | 30+ days overdue  | ⚠ Escalated       | Flagged for legal/finance review     | Assign to manager       |

---

## Setup Instructions

### 1. Clone the repo

```bash
git clone https://github.com/your-username/finance-email-agent.git
cd finance-email-agent
```

### 2. Create virtual environment

```bash
python -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Configure environment

```bash
cp .env.example .env
```

Edit `.env` and fill in:
- `OPENAI_API_KEY` — get from [platform.openai.com/api-keys](https://platform.openai.com/api-keys)
- `SMTP_*` credentials — if you want live email sending
- Leave `DRY_RUN=true` for safe testing

### 4. Add invoice data

Edit `data/invoices.csv` or upload your own file via the Streamlit UI.

Required columns: `invoice_no, client_name, contact_person, contact_email, amount, currency, due_date, follow_up_count`

---

## Running the Agent

### Streamlit Dashboard (recommended)

```bash
streamlit run app.py
```

Opens at `http://localhost:8501`

Features:
- Invoice queue with stage classification
- Run agent with real-time progress
- Single email preview
- Audit trail with CSV export

### Command Line (for cron/CI)

```bash
# Dry run (default)
python run_agent.py

# Custom file, dry run
python run_agent.py --file data/myinvoices.csv --dry-run

# Live mode (sends real emails)
python run_agent.py --live
```

### Schedule with cron (daily at 9am)

```cron
0 9 * * * cd /path/to/finance-email-agent && venv/bin/python run_agent.py >> logs/cron.log 2>&1
```

---

## LLM & Framework Choice

| Component | Choice | Rationale |
|---|---|---|
| **LLM** | Claude gpt-4o | Best cost-to-quality ratio; strong structured JSON output; large context window for email body generation |
| **Framework** | LangChain (langchain-openai) | Mature ecosystem; clean ChatModel abstraction; easy to swap LLM provider; built-in output parsers |
| **Output format** | Pydantic + JSON mode | Forces structured output; validation catches hallucinations before they reach the user |
| **Architecture** | Plan-and-Execute | Deterministic pipeline — ReAct adds overhead without benefit for this use case |

---

## Security Risk Mitigation

| Risk | Mitigation |
|---|---|
| **Prompt Injection** | All dynamic values (`invoice_no`, `client_name`, etc.) are sanitized via `_sanitize_text()` — strips backticks, angle brackets, control characters before injection into prompts |
| **Data Privacy / PII** | Audit log stores only first 200 chars of email body (no full PII body). Email addresses stored in DB — in production, mask with `email[:3]+"***"`. No PII printed to console logs |
| **API Key Exposure** | `OPENAI_API_KEY` loaded via `python-dotenv` from `.env` only. `.env` is in `.gitignore`. Never hardcoded. Production: use a secrets manager (AWS Secrets Manager / GCP Secret Manager) |
| **Hallucination Risk** | LLM prompted to output strict JSON only; response parsed with `json.loads()` → validated with Pydantic `GeneratedEmail` model. Invalid output raises `ValueError` and is caught/logged — not passed to sender |
| **Unauthorised Access** | Streamlit app should be deployed behind auth (Streamlit Cloud auth / nginx + basic auth). API key or OAuth on any exposed endpoint |
| **Email Spoofing** | Use a verified sender domain. Configure SPF, DKIM, and DMARC records at your DNS provider. TLS enforced via `STARTTLS` in `email_sender.py` |
| **Escalation Cap** | Hard-coded check: invoices > 30 days overdue are **never** emailed — only flagged in audit log with `send_status = "escalated"` |

---

## Sample Output

### Dry-run email log (`logs/dry_run_emails/`)

```
DRY RUN — Email NOT sent
============================================================
Timestamp : 2025-05-14T10:23:11 UTC
To        : Mr. Rajesh Kumar <rajesh@example.com>
Stage     : 1
Tone      : Warm and Friendly
Subject   : Quick Reminder – INV-2025-001 | ₹45,000 Due
============================================================

Dear Mr. Rajesh Kumar,

I hope this message finds you well! I'm reaching out with a gentle 
reminder that Invoice #INV-2025-001 for ₹45,000 was due on 09 May 2025...
```

### Audit trail (SQLite → CSV export)

| timestamp | invoice_no | client_name | days_overdue | stage | tone | send_status |
|---|---|---|---|---|---|---|
| 2025-05-14 10:23 | INV-2025-001 | Rajesh Enterprises | 5 | 1 | Warm and Friendly | dry_run |
| 2025-05-14 10:23 | INV-2025-004 | Sharma Tech | 26 | 4 | Stern and Urgent | dry_run |
| 2025-05-14 10:23 | INV-2025-005 | Gupta Chemicals | 35 | escalated | Escalated | escalated |

---

## Project Structure

```
finance-email-agent/
├── app.py                    # Streamlit dashboard
├── run_agent.py              # CLI runner
├── requirements.txt
├── .env.example              # Template — copy to .env
├── .gitignore
├── data/
│   └── invoices.csv          # Sample invoice data
├── agents/
│   ├── orchestrator.py       # Main pipeline (plan-and-execute)
│   ├── data_agent.py         # CSV/Excel ingestion + classification
│   ├── email_agent.py        # LangChain + Claude email generator
│   └── email_sender.py       # SMTP / dry-run dispatcher
├── utils/
│   ├── config.py             # Env-based config
│   ├── models.py             # Pydantic data models
│   └── audit_db.py           # SQLite audit trail
└── logs/
    ├── audit.db              # Auto-created SQLite DB
    └── dry_run_emails/       # Dry-run email text files
```

---

## Deliverables Checklist

- [x] GitHub Repository with source code, `.env.example`, `requirements.txt`, `README.md`
- [x] Agent architecture diagram (see above)
- [x] LLM & framework choice with rationale
- [x] Security mitigations documented (mandatory section)
- [x] Streamlit dashboard (UI)
- [x] CLI runner (for cron scheduling)
- [x] Sample invoice CSV
- [x] Dry-run mode (safe for testing)
- [x] SQLite audit trail with CSV export

---

## Pro Tips

- Start with `DRY_RUN=true` — safe, logs emails to `logs/dry_run_emails/`
- Use the **Preview Email** tab to test individual invoice emails before batch runs
- The audit trail exports to CSV for sharing with mentors/reviewers
- Add [LangSmith](https://smith.langchain.com) tracing: set `LANGCHAIN_TRACING_V2=true` and `LANGCHAIN_API_KEY` in `.env`
