"""
app.py — Streamlit dashboard for the Finance Credit Follow-Up Email Agent.

Run with:  streamlit run app.py
"""
import os
import sys
import time
from pathlib import Path
from datetime import date, datetime

import pandas as pd
import streamlit as st

# ── Path setup ───────────────────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).parent))

from utils.config import DRY_RUN, COMPANY_NAME, AUDIT_DB_PATH, STAGE_TONE, OPENAI_API_KEY
from utils.audit_db import init_db, fetch_all
from agents.data_agent import load_invoices, classify_invoices, get_overdue_summary
from agents.orchestrator import run_agent
from agents.email_agent import generate_email
from agents.email_sender import send_or_simulate
from utils.models import InvoiceRecord, GeneratedEmail, EscalationFlag, AuditEntry
from utils.audit_db import log_entry

# ── Page config ──────────────────────────────────────────────────────
st.set_page_config(
    page_title="Credit Follow-Up Agent",
    page_icon="💼",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Init DB ──────────────────────────────────────────────────────────
init_db(AUDIT_DB_PATH)

# ── Custom CSS ───────────────────────────────────────────────────────
st.markdown("""
<style>
.main { background-color: #f8f9fb; }
.metric-card { background: white; border-radius: 12px; padding: 1.2rem 1.5rem;
               border: 1px solid #e5e7eb; }
.stage-badge { display: inline-block; padding: 3px 10px; border-radius: 20px;
               font-size: 12px; font-weight: 600; }
.s1 { background: #dcfce7; color: #166534; }
.s2 { background: #fef9c3; color: #854d0e; }
.s3 { background: #ffedd5; color: #9a3412; }
.s4 { background: #fee2e2; color: #991b1b; }
.esc { background: #ede9fe; color: #4c1d95; }
</style>
""", unsafe_allow_html=True)

# ── Sidebar ──────────────────────────────────────────────────────────
with st.sidebar:
    st.title("⚙️ Agent Settings")
    st.markdown("---")

    uploaded_file = st.file_uploader(
        "Upload Invoice CSV / Excel",
        type=["csv", "xlsx", "xls"],
        help="Required columns: invoice_no, client_name, contact_person, contact_email, amount, currency, due_date, follow_up_count"
    )

    dry_run_toggle = st.toggle(
        "Dry Run Mode (no real emails)",
        value=DRY_RUN,
        help="When ON, emails are logged to file instead of sent via SMTP"
    )

    st.markdown("---")
    st.markdown(f"**Company:** {COMPANY_NAME}")
    st.markdown(f"**Model:** gpt-4o (OpenAI)")
    st.markdown(f"**DB:** `{AUDIT_DB_PATH}`")

    api_key_set = bool(os.getenv("OPENAI_API_KEY", ""))
    if api_key_set:
        st.success("✅ API key loaded from .env")
    else:
        st.error("❌ OPENAI_API_KEY not set in .env")

# ── Load data ────────────────────────────────────────────────────────
data_path = "data/invoices.csv"

if uploaded_file:
    tmp_path = f"data/uploaded_{uploaded_file.name}"
    Path("data").mkdir(exist_ok=True)
    with open(tmp_path, "wb") as f:
        f.write(uploaded_file.getbuffer())
    data_path = tmp_path

try:
    records, load_errors = load_invoices(data_path)
except Exception as e:
    st.error(f"Could not load data: {e}")
    records, load_errors = [], []

if load_errors:
    with st.expander(f"⚠️ {len(load_errors)} row(s) skipped during validation"):
        for err in load_errors:
            st.warning(err)

# ── Header ───────────────────────────────────────────────────────────
st.title("💼 Finance Credit Follow-Up Agent")
st.caption(f"AI-powered payment reminder engine · {'🟡 Dry Run' if dry_run_toggle else '🟢 Live Mode'}")

# ── Metrics row ──────────────────────────────────────────────────────
if records:
    summary = get_overdue_summary(records)
    classified = classify_invoices(records)

    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("Total Invoices", summary["total_invoices"])
    c2.metric("Stage 1 (1–7d)", summary["stage_1"], delta="Warm")
    c3.metric("Stage 2 (8–14d)", summary["stage_2"], delta="Firm")
    c4.metric("Stage 3 (15–21d)", summary["stage_3"], delta="Formal")
    c5.metric("Stage 4 (22–30d)", summary["stage_4"], delta="Urgent")
    c6.metric("Escalated (30d+)", summary["escalated"], delta_color="inverse")

    ar = summary["total_overdue_amount"]
    st.info(f"**Total AR Overdue: ₹{ar:,.0f}**  |  {sum([summary['stage_1'], summary['stage_2'], summary['stage_3'], summary['stage_4'], summary['escalated']])} invoices need attention")

st.markdown("---")

# ── Tabs ─────────────────────────────────────────────────────────────
tab1, tab2, tab3, tab4 = st.tabs(["📋 Invoice Queue", "▶️ Run Agent", "📧 Preview Email", "📁 Audit Trail"])

# ── TAB 1: Invoice Queue ─────────────────────────────────────────────
with tab1:
    if not records:
        st.warning("No invoices loaded. Upload a CSV or check `data/invoices.csv`.")
    else:
        classified = classify_invoices(records)
        rows = []
        for inv in records:
            d = inv.days_overdue
            if d == 0:
                stage_label = "Current"
                stage_class = "ok"
            elif d > 30:
                stage_label = "Escalated"
                stage_class = "esc"
            elif d <= 7:
                stage_label = "Stage 1"
                stage_class = "s1"
            elif d <= 14:
                stage_label = "Stage 2"
                stage_class = "s2"
            elif d <= 21:
                stage_label = "Stage 3"
                stage_class = "s3"
            else:
                stage_label = "Stage 4"
                stage_class = "s4"

            rows.append({
                "Invoice No.": inv.invoice_no,
                "Client": inv.client_name,
                "Contact": inv.contact_person,
                "Email": inv.contact_email,
                "Amount": inv.formatted_amount,
                "Due Date": str(inv.due_date),
                "Days Overdue": d if d > 0 else "—",
                "Stage": stage_label,
                "Follow-Ups Sent": inv.follow_up_count,
            })

        df = pd.DataFrame(rows)

        stage_filter = st.multiselect(
            "Filter by stage",
            ["Current", "Stage 1", "Stage 2", "Stage 3", "Stage 4", "Escalated"],
            default=["Stage 1", "Stage 2", "Stage 3", "Stage 4", "Escalated"]
        )

        filtered = df[df["Stage"].isin(stage_filter)] if stage_filter else df
        st.dataframe(filtered, use_container_width=True, hide_index=True)
        st.caption(f"Showing {len(filtered)} of {len(df)} invoices")

# ── TAB 2: Run Agent ─────────────────────────────────────────────────
with tab2:
    st.subheader("Run the Follow-Up Agent")
    st.markdown("""
    The agent will:
    1. Load and validate all invoices
    2. Classify each by days overdue → assign escalation stage
    3. Generate a personalised, tone-appropriate email via **GPT-4o (OpenAI)**
    4. Send (or log in dry-run) each email
    5. Write every action to the SQLite audit trail
    6. Flag 30d+ invoices for legal review — no automated email sent
    """)

    col1, col2 = st.columns([1, 3])
    with col1:
        run_btn = st.button("▶️ Run Agent Now", type="primary", use_container_width=True)
    with col2:
        st.info(f"Mode: {'🟡 Dry Run — emails will be logged, not sent' if dry_run_toggle else '🟢 Live — real emails will be sent via SMTP'}")

    if run_btn:
        if not api_key_set:
            st.error("Cannot run: OPENAI_API_KEY is not set. Add it to your .env file.")
        else:
            progress_bar = st.progress(0)
            status_text = st.empty()

            def ui_callback(msg, current, total):
                if total > 0:
                    progress_bar.progress(current / total)
                status_text.text(msg)

            with st.spinner("Agent running..."):
                result = run_agent(
                    filepath=data_path,
                    dry_run=dry_run_toggle,
                    progress_callback=ui_callback,
                )

            progress_bar.progress(1.0)
            status_text.text("✅ Agent completed!")

            s = result["summary"]
            st.success(f"Done! Processed {s['total_processed']} invoices — {s['sent']} emails {'logged' if dry_run_toggle else 'sent'}, {s['escalated']} escalated, {s['failed']} failed.")

            if result["results"]:
                st.subheader("Results")
                result_rows = [r.to_dict() for r in result["results"]]
                st.dataframe(pd.DataFrame(result_rows), use_container_width=True, hide_index=True)

# ── TAB 3: Preview Email ─────────────────────────────────────────────
with tab3:
    st.subheader("Preview a Single Email")
    st.markdown("Generate and preview one email without running the full agent.")

    if not records:
        st.warning("Load invoices first.")
    else:
        overdue_records = [r for r in records if r.days_overdue > 0]
        if not overdue_records:
            st.info("No overdue invoices found.")
        else:
            inv_options = {f"{r.invoice_no} — {r.client_name} ({r.days_overdue}d overdue)": r for r in overdue_records}
            selected_label = st.selectbox("Select Invoice", list(inv_options.keys()))
            selected_inv = inv_options[selected_label]

            d = selected_inv.days_overdue
            if d > 30:
                auto_stage = None
            elif d <= 7: auto_stage = 1
            elif d <= 14: auto_stage = 2
            elif d <= 21: auto_stage = 3
            else: auto_stage = 4

            col_a, col_b = st.columns(2)
            with col_a:
                stage_override = st.selectbox(
                    "Stage (auto-detected, can override)",
                    [1, 2, 3, 4],
                    index=(auto_stage - 1) if auto_stage else 0,
                )
            with col_b:
                st.metric("Days Overdue", d)
                st.metric("Auto Stage", f"Stage {auto_stage}" if auto_stage else "Escalated")

            if st.button("✨ Generate Email Preview", type="primary"):
                if not api_key_set:
                    st.error("OPENAI_API_KEY not set.")
                else:
                    with st.spinner(f"Generating Stage {stage_override} email..."):
                        result = generate_email(selected_inv, stage_override)

                    if isinstance(result, GeneratedEmail):
                        st.success("Email generated!")

                        st.markdown(f"**To:** {selected_inv.contact_person} `<{selected_inv.contact_email}>`")
                        st.markdown(f"**Stage {result.stage} — {result.tone}**")
                        st.markdown(f"**Subject:** {result.subject}")
                        st.markdown("---")
                        st.text_area("Email Body", result.body, height=300)

                        if st.button("📋 Log this email to Audit Trail"):
                            entry = AuditEntry(
                                invoice_no=selected_inv.invoice_no,
                                client_name=selected_inv.client_name,
                                contact_email=selected_inv.contact_email,
                                amount=selected_inv.amount,
                                currency=selected_inv.currency,
                                days_overdue=d,
                                stage=stage_override,
                                tone=result.tone,
                                subject=result.subject,
                                body_preview=result.body[:200],
                                send_status="dry_run",
                                dry_run=True,
                            )
                            log_entry(entry, AUDIT_DB_PATH)
                            st.success("Logged to audit trail.")
                    elif isinstance(result, EscalationFlag):
                        st.warning(f"⚠️ This invoice ({d} days overdue) is flagged for escalation. No email will be generated.")

# ── TAB 4: Audit Trail ───────────────────────────────────────────────
with tab4:
    st.subheader("Audit Trail")
    st.caption("All agent actions logged here. Newest first.")

    col_refresh, col_filter = st.columns([1, 3])
    with col_refresh:
        if st.button("🔄 Refresh"):
            st.rerun()

    audit_rows = fetch_all(AUDIT_DB_PATH)

    if not audit_rows:
        st.info("No audit entries yet. Run the agent or preview an email.")
    else:
        with col_filter:
            status_filter = st.multiselect(
                "Filter by status",
                ["sent", "dry_run", "escalated", "failed"],
                default=["sent", "dry_run", "escalated", "failed"]
            )

        df_audit = pd.DataFrame(audit_rows)
        df_audit["timestamp"] = pd.to_datetime(df_audit["timestamp"]).dt.strftime("%Y-%m-%d %H:%M UTC")
        df_audit["dry_run"] = df_audit["dry_run"].map({1: "Yes", 0: "No"})

        display_cols = ["timestamp", "invoice_no", "client_name", "contact_email",
                        "amount", "currency", "days_overdue", "stage", "tone",
                        "subject", "send_status", "dry_run", "error_message"]

        filtered_audit = df_audit[df_audit["send_status"].isin(status_filter)] if status_filter else df_audit
        st.dataframe(filtered_audit[display_cols], use_container_width=True, hide_index=True)
        st.caption(f"{len(filtered_audit)} entries shown")

        csv = filtered_audit[display_cols].to_csv(index=False)
        st.download_button(
            "⬇️ Download Audit Log CSV",
            csv,
            file_name=f"audit_log_{datetime.utcnow().strftime('%Y%m%d_%H%M')}.csv",
            mime="text/csv"
        )
