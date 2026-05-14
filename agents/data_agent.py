"""
data_agent.py — Ingests invoice data from CSV or Excel files.
Validates every row with Pydantic before passing downstream.
"""
from __future__ import annotations
from datetime import date
from pathlib import Path
from typing import List, Tuple

import pandas as pd

from utils.models import InvoiceRecord
from utils.config import STAGE_THRESHOLDS, ESCALATION_THRESHOLD


def load_invoices(filepath: str) -> Tuple[List[InvoiceRecord], List[str]]:
    """
    Load invoices from CSV or Excel.
    Returns (valid_records, error_messages).
    Invalid rows are skipped and reported — agent continues with valid ones.
    """
    path = Path(filepath)
    if not path.exists():
        raise FileNotFoundError(f"Data file not found: {filepath}")

    if path.suffix.lower() in (".xlsx", ".xls"):
        df = pd.read_excel(filepath, dtype=str)
    elif path.suffix.lower() == ".csv":
        df = pd.read_csv(filepath, dtype=str)
    else:
        raise ValueError(f"Unsupported file type: {path.suffix}")

    df.columns = [c.strip().lower().replace(" ", "_") for c in df.columns]

    records: List[InvoiceRecord] = []
    errors: List[str] = []

    for idx, row in df.iterrows():
        row_num = idx + 2  # 1-indexed, skip header
        try:
            record = InvoiceRecord(
                invoice_no=str(row.get("invoice_no", "")).strip(),
                client_name=str(row.get("client_name", "")).strip(),
                contact_person=str(row.get("contact_person", "")).strip(),
                contact_email=str(row.get("contact_email", "")).strip(),
                amount=float(str(row.get("amount", "0")).replace(",", "")),
                currency=str(row.get("currency", "INR")).strip().upper(),
                due_date=pd.to_datetime(row.get("due_date")).date(),
                follow_up_count=int(str(row.get("follow_up_count", "0")).strip() or "0"),
            )
            records.append(record)
        except Exception as e:
            errors.append(f"Row {row_num} skipped — {e}")

    return records, errors


def classify_invoices(records: List[InvoiceRecord]) -> dict:
    """
    Classify invoices into buckets:
    - current: not yet overdue
    - by_stage: {1: [...], 2: [...], 3: [...], 4: [...]}
    - escalated: >30 days overdue
    """
    result = {
        "current": [],
        "by_stage": {1: [], 2: [], 3: [], 4: []},
        "escalated": [],
    }
    for inv in records:
        d = inv.days_overdue
        if d == 0:
            result["current"].append(inv)
        elif d > ESCALATION_THRESHOLD:
            result["escalated"].append(inv)
        else:
            for stage, (lo, hi) in STAGE_THRESHOLDS.items():
                if lo <= d <= hi:
                    result["by_stage"][stage].append(inv)
                    break
    return result


def get_overdue_summary(records: List[InvoiceRecord]) -> dict:
    classified = classify_invoices(records)
    total_overdue_amount = sum(
        inv.amount
        for stage_list in classified["by_stage"].values()
        for inv in stage_list
    ) + sum(inv.amount for inv in classified["escalated"])

    return {
        "total_invoices": len(records),
        "current": len(classified["current"]),
        "stage_1": len(classified["by_stage"][1]),
        "stage_2": len(classified["by_stage"][2]),
        "stage_3": len(classified["by_stage"][3]),
        "stage_4": len(classified["by_stage"][4]),
        "escalated": len(classified["escalated"]),
        "total_overdue_amount": total_overdue_amount,
    }
