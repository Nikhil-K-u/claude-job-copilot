#!/usr/bin/env python3
"""Print everything waiting on the user, oldest first: one line per tracker row.

    python3 tools/action_items.py [--tracker job_search_tracker.csv]

Sections:
  ACTION     status action_needed - an employer replied and waits on the user (form, photo, screening Qs)
  WAITING    status in-progress - a filled form waits on the user's login, OTP or CAPTCHA
  INTERVIEW  status interview - prepare or follow up

Why (2026-10-19): /gmail-sync had read three employer replies (a photo upload request, screening
questions and a details request), marked them processed, and left them in the notes column. Nothing listed them again, so three live leads sat for 1-3 weeks.
Run this at the start of every apply session and after every /gmail-sync.
"""
import argparse
import csv
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SECTIONS = [("action_needed", "ACTION"), ("in-progress", "WAITING"), ("interview", "INTERVIEW")]


def last_note(notes: str) -> str:
    parts = [p.strip() for p in notes.split("|") if p.strip()]
    return parts[-1] if parts else ""


def days_since(row: dict, today: date) -> int | None:
    m = re.match(r"20\d\d-\d\d-\d\d", row.get("date", ""))
    return (today - date.fromisoformat(m.group(0))).days if m else None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tracker", default=str(ROOT / "job_search_tracker.csv"))
    args = ap.parse_args()
    with open(args.tracker, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    today = date.today()
    total = 0
    for status, label in SECTIONS:
        hits = [r for r in rows if r.get("status", "").strip() == status]
        if not hits:
            continue
        hits.sort(key=lambda r: r.get("date", ""))
        print(f"{label} ({len(hits)})")
        for r in hits:
            d = days_since(r, today)
            age = f"{d}d" if d is not None else "?"
            print(f"  {r['date']}  {age:>4}  {r['company']} | {r['role'][:50]} | {last_note(r.get('notes', ''))[:160]}")
        total += len(hits)
    if not total:
        print("Nothing waiting on you.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
