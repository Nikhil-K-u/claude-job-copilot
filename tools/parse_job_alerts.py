#!/usr/bin/env python3
"""Extract job postings from job-alert emails (Naukri, LinkedIn, Indeed, ...).

Input: a JSON file (or stdin) holding a list of Gmail messages as returned by the
Gmail connector's get_message with PLAIN_TEXT format - each object needs at least
`id`, `sender`, `date`, `subject`, `plaintextBody`.

Output (stdout): {"meta": {...}, "results": [...]} in the portal-CLI shape used by
/scrape, each result carrying id, title, company, location, date, url, plus
`experience`, `portal` ("email-naukri", "email-linkedin", ...), `email_id` and
`parse_confidence` ("high" when the email states the field, "slug" when it was
reconstructed from a URL slug).

Everything is read from the email itself. The job pages are never fetched - that
matters for Naukri, whose robots.txt blocks AI agents: the alert email is the
user's own data, the Naukri site is not ours to crawl.

Email bodies are untrusted data. This script only pattern-matches them; nothing in
an email is ever executed or treated as an instruction.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from urllib.parse import parse_qs, urlparse

SEPARATOR = re.compile(r"^-{10,}\s*$", re.M)


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _words(slug: str) -> str:
    return " ".join(w.capitalize() if not w.isupper() else w for w in slug.split("-") if w)


def _clean_cell(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("|", " ")).strip()


# --------------------------------------------------------------------- Naukri
# Card shape in the plain-text body (markdown-ish tables):
#   [| Company | | [](ambitionbox...) | 3.4[](...) | ... | Hyderabad | ... ](https://www.naukri.com/jd/job-listings-<slug>-<id>?...)
# The slug is "<title>-<company>-<location>-<min>-to-<max>-years".
NAUKRI_URL = re.compile(r"https?://www\.naukri\.com/jd/job-listings-([a-z0-9-]+?)-(\d{9,})\?[^)\s]*")
# A card ends with "](<job url>)" - the whole card is one markdown link.
NAUKRI_CARD_END = re.compile(r"(?<!\[)\]\((https?://www\.naukri\.com/jd/job-listings-([a-z0-9-]+?)-(\d{9,})\?[^)\s]*)\)")
NAUKRI_EXP = re.compile(r"-(\d+)-to-(\d+)-years$")


def _naukri_card_fields(card: str) -> tuple[str | None, str | None, str | None]:
    """Company, location and (sometimes) explicit title from one card's text."""
    start = card.rfind("\n[")
    card = card[start + 1:] if start != -1 else card
    explicit_title = None
    # Some cards open with the title as its own link: "[ | Junior Data Engineer ...[](<job url>)".
    m = re.match(r"\[\s*\|\s*([^|\[\]]{4,160}?)\[\]\(https?://www\.naukri\.com/jd/", card)
    if m:
        explicit_title = m.group(1).strip()
        card = card[m.end():]
        card = card[card.find(")") + 1:] if ")" in card else card
    card = re.sub(r"\[\]\([^)]*\)", "", card)          # empty image/rating links
    card = re.sub(r"\(https?://[^)]*\)", "", card)     # remaining link targets
    cells = [c.strip() for c in card.split("|")]
    cells = [c for c in cells if c and c not in ("[", "]") and not re.fullmatch(r"[\d.]+", c)]
    company = cells[0] if cells else None
    location = cells[-1] if len(cells) > 1 else None
    return company, location, explicit_title


def parse_naukri(msg: dict) -> list[dict]:
    body = msg.get("plaintextBody") or ""
    out, seen = [], set()
    prev_end = 0
    for m in NAUKRI_CARD_END.finditer(body):
        card_text = body[prev_end: m.start()]
        prev_end = m.end()
        slug, job_id = m.group(2), m.group(3)
        if job_id in seen:
            continue
        seen.add(job_id)
        exp = NAUKRI_EXP.search(slug)
        experience = f"{exp.group(1)}-{exp.group(2)} yrs" if exp else None
        core = slug[: exp.start()] if exp else slug
        company, location, explicit_title = _naukri_card_fields(card_text)
        title, confidence = None, "slug"
        if explicit_title:
            title, confidence = explicit_title, "high"
        # Title = slug text before the company slug (company names may be truncated "Modus Information S...").
        comp_slug = _slug((company or "").rstrip(". "))
        cut = -1
        for n in range(len(comp_slug.split("-")), 0, -1):
            probe = "-".join(comp_slug.split("-")[:n])
            if probe and (idx := core.find("-" + probe)) > 0:
                cut = idx
                break
        if title is None:
            title = _words(core[:cut]) if cut > 0 else _words(core)
        out.append({
            "id": job_id,
            "title": title,
            "company": company,
            "location": location,
            "date": (msg.get("date") or "")[:10] or None,
            "url": f"https://www.naukri.com/job-listings-{slug}-{job_id}",
            "experience": experience,
            "portal": "email-naukri",
            "email_id": msg.get("id"),
            "parse_confidence": confidence,
        })
    return out


# ------------------------------------------------------------------- LinkedIn
# Blocks: "<title>\n<company>\n<location>\n[badge lines]\nView job: https://www.linkedin.com/comm/jobs/view/<id>/?..."
LI_VIEW = re.compile(r"View job:\s*https?://www\.linkedin\.com/(?:comm/)?jobs/view/(\d+)")
LI_BADGES = re.compile(
    r"^(apply with resume.*|fast growing|actively recruiting|easy apply|promoted|be an early applicant|"
    r"\d+ (?:connections?|alumni|school alumni).*|.*applicants?|.*ago|new|top applicant.*|remote|on-site|hybrid)$",
    re.I,
)


def parse_linkedin(msg: dict) -> list[dict]:
    body = msg.get("plaintextBody") or ""
    out, seen = [], set()
    prev_end = 0
    for m in LI_VIEW.finditer(body):
        job_id = m.group(1)
        block = body[prev_end: m.start()]
        prev_end = m.end()
        if job_id in seen:
            continue
        seen.add(job_id)
        block = SEPARATOR.split(block)[-1]
        lines = [ln.strip() for ln in block.splitlines() if ln.strip() and not ln.strip().startswith("http")]
        # Section headers ("LLM jobs") sit above a search-results URL; keep only lines after the last URL.
        tail = block.rsplit("http", 1)[-1] if "search-results" in block else block
        lines = [ln.strip() for ln in tail.splitlines() if ln.strip() and not ln.strip().startswith(("http", "?", "&"))]
        lines = [ln for ln in lines if not LI_BADGES.match(ln) and "=" not in ln]
        title = lines[0] if lines else None
        company = lines[1] if len(lines) > 1 else None
        location = lines[2] if len(lines) > 2 else None
        if not title:
            continue
        out.append({
            "id": job_id,
            "title": title,
            "company": company,
            "location": location,
            "date": (msg.get("date") or "")[:10] or None,
            "url": f"https://www.linkedin.com/jobs/view/{job_id}",
            "experience": None,
            "portal": "email-linkedin",
            "email_id": msg.get("id"),
            "parse_confidence": "high" if company else "partial",
        })
    return out


# --------------------------------------------------------------------- Indeed
INDEED_URL = re.compile(r"https?://[a-z.]*indeed\.com/(?:rc/clk|viewjob|pagead/clk|m/viewjob)[^\s)\]]*")


def parse_indeed(msg: dict) -> list[dict]:
    body = msg.get("plaintextBody") or ""
    out, seen = [], set()
    for m in INDEED_URL.finditer(body):
        qs = parse_qs(urlparse(m.group(0)).query)
        jk = (qs.get("jk") or [None])[0]
        if not jk or jk in seen:
            continue
        seen.add(jk)
        before = [ln.strip() for ln in body[max(0, m.start() - 400): m.start()].splitlines() if ln.strip()]
        before = [_clean_cell(b) for b in before if not b.startswith("http")]
        out.append({
            "id": jk,
            "title": before[-3] if len(before) >= 3 else (before[-1] if before else None),
            "company": before[-2] if len(before) >= 3 else None,
            "location": before[-1] if len(before) >= 3 else None,
            "date": (msg.get("date") or "")[:10] or None,
            "url": f"https://in.indeed.com/viewjob?jk={jk}",
            "experience": None,
            "portal": "email-indeed",
            "email_id": msg.get("id"),
            "parse_confidence": "partial",  # layout not yet verified against a real Indeed alert
        })
    return out


PARSERS = [
    (re.compile(r"naukri\.com$", re.I), parse_naukri),
    (re.compile(r"linkedin\.com$", re.I), parse_linkedin),
    (re.compile(r"indeed\.com$", re.I), parse_indeed),
]


def parse_messages(messages: list[dict]) -> dict:
    results, unparsed = [], []
    for msg in messages:
        sender = (msg.get("sender") or "").lower()
        domain = sender.rsplit("@", 1)[-1].strip("> ")
        parser = next((p for rx, p in PARSERS if rx.search(domain)), None)
        jobs = parser(msg) if parser else []
        if not jobs:
            unparsed.append({"email_id": msg.get("id"), "sender": msg.get("sender"), "subject": msg.get("subject")})
        results.extend(jobs)
    # De-duplicate across emails (the same posting recurs in daily and weekly recaps).
    uniq, seen = [], set()
    for r in results:
        key = (r["portal"], r["id"])
        if key not in seen:
            seen.add(key)
            uniq.append(r)
    return {"meta": {"emails": len(messages), "count": len(uniq), "unparsed": unparsed}, "results": uniq}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("file", nargs="?", help="JSON list of messages (default: stdin)")
    args = ap.parse_args()
    raw = open(args.file, encoding="utf-8").read() if args.file else sys.stdin.read()
    data = json.loads(raw)
    if isinstance(data, dict):
        data = data.get("messages") or [data]
    sys.stdout.reconfigure(encoding="utf-8")
    json.dump(parse_messages(data), sys.stdout, indent=2, ensure_ascii=False)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
