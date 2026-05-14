"""
audit_db.py — SQLite audit trail. Logs every agent action with full metadata.
No full email bodies stored — only previews — to limit PII exposure in logs.
"""
import os
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from utils.models import AuditEntry


def _get_connection(db_path: str) -> sqlite3.Connection:
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: str) -> None:
    """Create the audit table if it does not exist."""
    conn = _get_connection(db_path)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS audit_log (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp       TEXT NOT NULL,
            invoice_no      TEXT NOT NULL,
            client_name     TEXT NOT NULL,
            contact_email   TEXT NOT NULL,
            amount          REAL NOT NULL,
            currency        TEXT NOT NULL,
            days_overdue    INTEGER NOT NULL,
            stage           TEXT NOT NULL,
            tone            TEXT NOT NULL,
            subject         TEXT NOT NULL,
            body_preview    TEXT NOT NULL,
            send_status     TEXT NOT NULL,
            dry_run         INTEGER NOT NULL,
            error_message   TEXT
        )
    """)
    conn.commit()
    conn.close()


def log_entry(entry: AuditEntry, db_path: str) -> int:
    """Insert one audit entry. Returns the new row id."""
    conn = _get_connection(db_path)
    cursor = conn.execute("""
        INSERT INTO audit_log
            (timestamp, invoice_no, client_name, contact_email, amount, currency,
             days_overdue, stage, tone, subject, body_preview, send_status, dry_run, error_message)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
    """, (
        entry.timestamp.isoformat(),
        entry.invoice_no,
        entry.client_name,
        entry.contact_email,   # stored as-is; in prod, consider masking with contact_email[:3]+"***"
        entry.amount,
        entry.currency,
        entry.days_overdue,
        str(entry.stage),
        entry.tone,
        entry.subject,
        entry.body_preview[:200],
        entry.send_status,
        int(entry.dry_run),
        entry.error_message,
    ))
    conn.commit()
    row_id = cursor.lastrowid
    conn.close()
    return row_id


def fetch_all(db_path: str) -> List[dict]:
    """Return all audit rows as dicts, newest first."""
    conn = _get_connection(db_path)
    rows = conn.execute("SELECT * FROM audit_log ORDER BY id DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def fetch_by_invoice(invoice_no: str, db_path: str) -> List[dict]:
    conn = _get_connection(db_path)
    rows = conn.execute(
        "SELECT * FROM audit_log WHERE invoice_no=? ORDER BY id DESC", (invoice_no,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]
