#!/usr/bin/env python3
"""Referral outreach queue: tracker -> LinkedIn connection notes -> log back.

Subcommands
  plan  [--days N] [--max M]   build queue.json from applied rows with no contact yet
  render <company> <name>      print the note for one recipient (validated, <=300 chars)
  quota                        print today's / this week's remaining invite budget
  log   <json>                 record one send result (sent_log.jsonl + tracker contact_person)
  sent  <profile_url>          exit 0 if this person was already contacted, 1 otherwise

The browser side is .claude/agents/linkedin-outreach.md (one company per agent);
/outreach (.claude/commands/outreach.md) drives the batch.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import re
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
TRACKER = REPO / "job_search_tracker.csv"
QUEUE = HERE / "queue.json"
SENT_LOG = HERE / "sent_log.jsonl"

NOTE_LIMIT = 200  # LinkedIn invite dialog caps at 200 (seen 2026-11-28, despite Premium)
MONTHLY_NOTE_CAP_HINT = 'LinkedIn shows remaining personalized invites per month in the dialog'
DAILY_CAP = 12
WEEKLY_CAP = 80
BANNED = re.compile(r"\b(solo|single-handedly|single handedly)\b", re.I)

# One pitch line per CV track. Facts only from CLAUDE.md profile.
PITCH = {
    "security": "[One-line security pitch: years of experience + certifications.]",
    "backend": "[One-line backend pitch: your strongest measurable result.]",
    "ai": "[One-line AI pitch: languages + LLM work.]",
}
PITCH_SHORT = "[Short pitch, e.g. 2 yrs Java/Python backend at Acme.]"

# Optional hand-checked notes per company (<=200 chars). Keys are lowercase company names.
SEEDED: dict[str, str] = {}
SEARCH_NAME: dict[str, str] = {}  # LinkedIn company name differs from tracker


def _track(row: dict) -> str:
    rt = (row.get("role_type") or "").lower()
    for t in ("security", "ai"):
        if t in rt:
            return t
    return "backend"


def _short_role(role: str) -> str:
    return re.sub(r"\s*\(.*?\)\s*", " ", role).strip()


def _search_urls(company: str, track: str) -> list[str]:
    from urllib.parse import quote
    name = SEARCH_NAME.get(company.lower(), re.sub(r"\s*\(.*?\)", "", company).strip())
    kw = {"security": "security engineer", "ai": "AI engineer", "backend": "software engineer"}[track]
    return [
        "https://www.linkedin.com/search/results/people/?keywords=" + quote(f"{name} [UNIVERSITY]"),
        "https://www.linkedin.com/search/results/people/?keywords=" + quote(f"{name} {kw} India"),
    ]


def templates_for(company: str, role: str, track: str) -> list[str]:
    """Candidate notes, best first. render() picks the first that fits."""
    out = []
    seed = SEEDED.get(company.lower())
    if seed:
        out.append(seed)
    r = _short_role(role)
    out.append(f"Hi {{name}}, I applied for {r} at {company}. {PITCH[track]} Open to a referral?")
    out.append(f"Hi {{name}}, I applied for {r} at {company}. {PITCH_SHORT} Open to a referral?")
    out.append(f"Hi {{name}}, I applied to {company}. {PITCH_SHORT} Would you be open to a referral?")
    return out


def render(templates: list[str], name: str, alum: bool = False) -> str:
    first = (name or "").strip().split()[0] if (name or "").strip() else "there"
    variants = [t.replace("{name},", "{name}, fellow alum here!", 1) for t in templates] if alum else []
    for t in variants + templates:
        note = t.replace("{name}", first)
        if BANNED.search(note):
            raise ValueError(f"banned phrase in note: {note!r}")
        if len(note) <= NOTE_LIMIT:
            return note
    raise ValueError(f"no template fits {NOTE_LIMIT} chars for name {first!r}")


def load_sent(path: Path = SENT_LOG) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text().splitlines() if l.strip()]


def _norm_url(u: str) -> str:
    return re.sub(r"[?#].*$", "", (u or "").strip()).rstrip("/").lower()


def already_sent(profile_url: str, sent: list[dict]) -> bool:
    key = _norm_url(profile_url)
    return bool(key) and any(_norm_url(s.get("profile_url", "")) == key for s in sent)


def quota(sent: list[dict], today: dt.date | None = None) -> dict:
    today = today or dt.date.today()
    week_ago = today - dt.timedelta(days=6)
    real = [s for s in sent if s.get("status") == "sent"]
    d = sum(1 for s in real if s.get("date") == today.isoformat())
    w = sum(1 for s in real if s.get("date", "") >= week_ago.isoformat())
    return {"today_left": max(0, min(DAILY_CAP - d, WEEKLY_CAP - w)), "sent_today": d, "sent_week": w,
            "blocked": any(s.get("status") == "limit" and s.get("date") == today.isoformat() for s in sent)}


def plan(rows: list[dict], sent: list[dict], days: int = 10, max_companies: int = 6,
         today: dt.date | None = None) -> list[dict]:
    today = today or dt.date.today()
    cutoff = (today - dt.timedelta(days=days)).isoformat()
    contacted = {s.get("company", "").lower() for s in sent if s.get("status") == "sent"}
    seen, out = set(), []
    for row in sorted(rows, key=lambda r: r.get("date", ""), reverse=True):
        company = (row.get("company") or "").strip()
        key = company.lower()
        if row.get("status") != "applied" or row.get("contact_person") or row.get("date", "") < cutoff:
            continue
        if key in seen or key in contacted or not company or company == "company":
            continue
        seen.add(key)
        track = _track(row)
        out.append({"company": company, "role": row.get("role", ""), "track": track,
                    "applied": row.get("date"), "job_url": row.get("source", ""),
                    "search_urls": _search_urls(company, track),
                    "templates": templates_for(company, row.get("role", ""), track)})
    # Seeded companies first (hand-checked notes), then most recent.
    out.sort(key=lambda q: q["company"].lower() not in SEEDED)
    return out[:max_companies]


def log_result(entry: dict, tracker: Path = TRACKER, sent_log: Path = SENT_LOG) -> None:
    entry = {"date": dt.date.today().isoformat(), **entry}
    with sent_log.open("a") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    if entry.get("status") != "sent" or not tracker.exists():
        return
    shutil.copy(tracker, tracker.with_suffix(".backup.csv"))
    with tracker.open(newline="") as f:
        reader = csv.DictReader(f)
        fields, rows = reader.fieldnames, list(reader)
    tag = f"{entry['name']} ({entry.get('profile_url', '')})"
    for row in rows:
        if row["company"].lower() == entry["company"].lower() and row["status"] == "applied":
            row["contact_person"] = "; ".join(x for x in [row["contact_person"], tag] if x)
            row["notes"] = (row["notes"] + f" | referral note sent {entry['date']} to {entry['name']}").strip(" |")
            break
    with tracker.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def _read_tracker() -> list[dict]:
    with TRACKER.open(newline="") as f:
        return list(csv.DictReader(f))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan"); p.add_argument("--days", type=int, default=10); p.add_argument("--max", type=int, default=6)
    r = sub.add_parser("render"); r.add_argument("company"); r.add_argument("name"); r.add_argument("--alum", action="store_true")
    sub.add_parser("quota")
    lg = sub.add_parser("log"); lg.add_argument("json")
    s = sub.add_parser("sent"); s.add_argument("profile_url")
    a = ap.parse_args(argv)
    sent = load_sent()

    if a.cmd == "plan":
        q = plan(_read_tracker(), sent, a.days, a.max)
        QUEUE.write_text(json.dumps(q, indent=2, ensure_ascii=False))
        print(json.dumps({"quota": quota(sent), "companies": [f"{x['company']} | {x['role']} | {x['track']}" for x in q]}, indent=2))
    elif a.cmd == "render":
        q = json.loads(QUEUE.read_text()) if QUEUE.exists() else []
        item = next((x for x in q if x["company"].lower() == a.company.lower()), None)
        tpls = item["templates"] if item else templates_for(a.company, "", "backend")
        note = render(tpls, a.name, a.alum)
        print(note); print(f"[{len(note)} chars]", file=sys.stderr)
    elif a.cmd == "quota":
        print(json.dumps(quota(sent)))
    elif a.cmd == "log":
        log_result(json.loads(a.json)); print("logged")
    elif a.cmd == "sent":
        return 0 if already_sent(a.profile_url, sent) else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
