"""
run_agent.py — Command-line interface for running the agent headlessly.
Useful for scheduled cron jobs / GitHub Actions.

Usage:
    python run_agent.py                          # uses data/invoices.csv, dry_run from .env
    python run_agent.py --file data/myfile.csv   # custom file
    python run_agent.py --live                   # override dry_run → send real emails
    python run_agent.py --dry-run                # force dry run regardless of .env
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from agents.orchestrator import run_agent
from utils.audit_db import fetch_all
from utils.config import AUDIT_DB_PATH


def main():
    parser = argparse.ArgumentParser(description="Finance Credit Follow-Up Email Agent")
    parser.add_argument("--file", default="data/invoices.csv", help="Path to CSV or Excel invoice file")
    parser.add_argument("--dry-run", dest="dry_run", action="store_true", default=None, help="Force dry-run mode (no real emails)")
    parser.add_argument("--live", dest="live", action="store_true", default=False, help="Force live mode (sends real emails)")
    args = parser.parse_args()

    dry_run = None
    if args.live:
        dry_run = False
    elif args.dry_run:
        dry_run = True

    print(f"\n{'='*60}")
    print(f"  Finance Credit Follow-Up Agent")
    print(f"  File : {args.file}")
    print(f"  Mode : {'DRY RUN' if dry_run else 'LIVE' if dry_run is False else 'FROM .env'}")
    print(f"{'='*60}\n")

    def cli_progress(msg, current, total):
        if total:
            pct = int(current / total * 100)
            bar = "█" * (pct // 5) + "░" * (20 - pct // 5)
            print(f"  [{bar}] {pct:3d}%  {msg}")
        else:
            print(f"  {msg}")

    result = run_agent(
        filepath=args.file,
        dry_run=dry_run,
        progress_callback=cli_progress,
    )

    s = result["summary"]
    print(f"\n{'─'*60}")
    print(f"  Results Summary")
    print(f"{'─'*60}")
    print(f"  Total processed : {s['total_processed']}")
    print(f"  Emails sent     : {s['sent']}")
    print(f"  Escalated       : {s['escalated']}")
    print(f"  Failed          : {s['failed']}")
    print(f"  Dry run         : {s['dry_run']}")

    if result["errors"]:
        print(f"\n  ⚠ Data load warnings:")
        for e in result["errors"]:
            print(f"    - {e}")

    if result["results"]:
        print(f"\n  Detailed Results:")
        print(f"  {'Invoice':<18} {'Client':<22} {'Stage':<10} {'Status':<12} {'Message'}")
        print(f"  {'─'*17} {'─'*21} {'─'*9} {'─'*11} {'─'*20}")
        for r in result["results"]:
            d = r.to_dict()
            print(f"  {d['invoice_no']:<18} {d['client'][:20]:<22} {d['stage']:<10} {d['send_status']:<12} {d['message'][:50]}")

    print(f"\n  Audit log: {AUDIT_DB_PATH}")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    main()
