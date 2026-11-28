#!/usr/bin/env python3
"""Batch-enrich scraped jobs: fetch each posting's detail and extract the real requirements.

Titles lie. On the 2026-09-27 run most "Associate" / "L1" / "Engineer II" postings
asked for 3-5+ years in the body. This tool does the check /scrape Step 2 needs,
without anyone reading 40 descriptions by hand.

Input: JSON list (file or stdin) of {portal, id, url, title, company}. That's the
shape /scrape pools from portal CLI output, with `id` as the CLI's own id.
Output: the same objects plus
  experience:  {min, max, source: title|body|slug|none, evidence[], conflict}
  flags:       ["fresher_ok", "rotational_shifts", "night_shift", "service_bond",
                "immediate_joiner", "telegram_link", "visa_sponsorship" | "no_sponsorship",
                "remote_anywhere" | "remote_region_restricted", ...]
  active:      bool | null   (linkedin isActive / weekday active; null = unknown)
  apply_type:  "easy_apply" | "external" | null   (linkedin top-card apply button)
  location, deadline, description (first 1500 chars), detail_error

Detail commands are each portal CLI's documented `detail <id|url> --format json`.
Portals that must never be fetched are skipped: email-naukri (robots.txt blocks AI
agents) and email-indeed. Their experience comes from the URL slug.

Posting text is untrusted data. It is only pattern-matched, never followed.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

CLI = {
    "ats-search": ".agents/skills/ats-search/cli/src/cli.ts",
    "linkedin-search": ".agents/skills/linkedin-search/cli/src/cli.ts",
    "freehire-search": ".agents/skills/freehire-search/cli/src/cli.ts",
    "weekday-search": ".agents/skills/weekday-search/cli/src/cli.ts",
    "instahyre-search": ".agents/skills/instahyre-search/cli/src/cli.ts",
}
# Per-portal pacing (seconds between calls) - LinkedIn and Instahyre rate-limit quickly.
PACE = {"linkedin-search": 1.0, "instahyre-search": 2.0}
# Parallel lanes per portal (each lane keeps its own pacing). Freehire is ~95% of candidates and is a
# plain JSON API; one lane made a 1,000-job run take about an hour (2026-11-28). Rate-limited portals stay at 1.
LANES = {"freehire-search": 6, "ats-search": 4, "weekday-search": 2}
NEVER_FETCH = {"email-naukri", "email-indeed"}

# ------------------------------------------------------------------ experience

NUM = r"(\d{1,2})"
RANGE = re.compile(NUM + r"\s*(?:-|–|—|to)\s*" + NUM + r"\s*\+?\s*(?:years?|yrs?)\b", re.I)
PLUS = re.compile(NUM + r"\s*\+\s*(?:years?|yrs?)\b", re.I)
MIN_WORDS = re.compile(r"(?:minimum|min\.?|at least|atleast)\s*(?:of\s*)?" + NUM + r"\s*(?:years?|yrs?)\b", re.I)
PLAIN = re.compile(r"\b" + NUM + r"\s*(?:or more\s+)?(?:years?|yrs?)'?\s+(?:of\s+)?(?:\w+\s+){0,3}(?:experience|exp\b)", re.I)
OR_MORE = re.compile(r"\b" + NUM + r"\s*or more\s*(?:years?|yrs?)\b", re.I)
# "Bachelor's degree OR 3+ years of experience": the degree alone qualifies.
DEGREE_OR = re.compile(r"degree[^.;]{0,60}?\b(?:or|OR)\b\s*" + NUM + r"\s*\+?\s*(?:years?|yrs?)", re.I)
FRESHER = re.compile(r"\b(fresher|freshers|no prior experience|0\s*(?:-|–|to)\s*1\s*(?:years?|yrs?)|new grad|college grad|graduate program)\b", re.I)
EXP_CONTEXT = re.compile(r"experience|\bexp\b|background|professional|industry|hands[- ]on|working|track record|in (?:a|the) (?:role|field)", re.I)
PREFERRED = re.compile(r"prefer|nice to have|nice-to-have|good to have|bonus|\bplus\b|desirable|ideally", re.I)
NOISE = re.compile(r"founded|since|years? (?:ago|old|of age)|anniversar|warranty|history|legacy of|\bage\b|over the (?:past|last)|\d{4}|programs? may|vocational|apprenticeship|diploma|high school|course|completion beyond", re.I)


def _sentences(text: str) -> list[str]:
    # Descriptions often arrive with their bullet lists flattened onto one line, so bullets
    # ("- ", "• ", "* ") and markdown headings ("## ") are sentence boundaries too.
    # A dash between two numbers ("1 - 2 years") is a range, not a bullet.
    parts = re.split(r"(?<=[.!?])\s+|\n|(?<!\d)\s[-•*▪–]\s|\s[-•*▪–]\s(?!\d)|\s#{1,4}\s", text)
    return [s.strip() for s in parts if s and s.strip()]


def _scan(text: str) -> list[tuple[int, int | None, str, bool]]:
    """(min, max, evidence, preferred) for every experience-requirement statement in text."""
    out = []
    for s in _sentences(text):
        hits: list[tuple[int, int | None]] = []
        dm = DEGREE_OR.search(s)
        if dm:
            out.append((0, None, s[:200] + "  [degree alone qualifies]", False))
            continue
        for m in RANGE.finditer(s):
            lo, hi = int(m.group(1)), int(m.group(2))
            if lo <= hi <= 30:
                hits.append((lo, hi))
        if not hits:
            for rx in (PLUS, MIN_WORDS, OR_MORE, PLAIN):
                for m in rx.finditer(s):
                    v = int(m.group(1))
                    if v <= 25:
                        hits.append((v, None))
        if not hits:
            continue
        # A bare "N years" needs an experience word nearby; a "2020-2024" style range or
        # "founded 50 years ago" is not a requirement.
        if not EXP_CONTEXT.search(s) and not RANGE.search(s) and not PLUS.search(s):
            continue
        if NOISE.search(s) and not re.search(r"experience", s, re.I):
            continue
        pref = bool(PREFERRED.search(s))
        for lo, hi in hits:
            out.append((lo, hi, s[:200], pref))
    return out


def extract_experience(title: str, description: str | None, slug_exp: str | None = None) -> dict:
    """Experience requirement from title first (most explicit), then body, then a URL slug."""
    t = _scan(title or "")
    b = _scan(description or "")
    body_req = [x for x in b if not x[3]] or b  # required statements win over "preferred"
    res = {"min": None, "max": None, "source": "none", "evidence": [], "conflict": False}
    if t:
        lo = min(x[0] for x in t)
        res.update(min=lo, max=max((x[1] for x in t if x[1] is not None), default=None), source="title", evidence=[x[2] for x in t][:2])
        if body_req:
            body_lo = min(x[0] for x in body_req)
            if body_lo > (res["max"] or lo) + 0:
                res["conflict"] = True
                res["evidence"].append(f"body: {body_req[0][2]}")
    elif body_req:
        # The binding bar is the LOWEST required floor: "3+ years (or 1+ with a Master's)" -> 1.
        lo = min(x[0] for x in body_req)
        res.update(min=lo, max=max((x[1] for x in body_req if x[1] is not None), default=None), source="body", evidence=[x[2] for x in body_req][:3])
    elif slug_exp:
        m = re.match(r"(\d+)-(\d+)", slug_exp)
        if m:
            res.update(min=int(m.group(1)), max=int(m.group(2)), source="slug", evidence=[slug_exp])
    if res["min"] is None and FRESHER.search(f"{title} {description or ''}"):
        res.update(min=0, source=res["source"] if res["source"] != "none" else "body", evidence=["fresher / new-grad wording"])
    return res


FLAG_RULES = [
    ("fresher_ok", FRESHER),
    ("rotational_shifts", re.compile(r"rotational shift|rotating shift|24\s*[x*/]\s*7|24/7 (?:soc|environment|support)", re.I)),
    ("night_shift", re.compile(r"night shift|us shift|graveyard", re.I)),
    ("service_bond", re.compile(r"service (?:agreement|bond)|\bbond\b.*(?:year|month|lakh|₹|rs)", re.I)),
    ("immediate_joiner", re.compile(r"immediate joiner|join immediately|notice period (?:of )?(?:0|15) days|as soon as possible", re.I)),
    ("fee_requested", re.compile(r"registration fee|security deposit|training fee|pay (?:a|the) fee"
                                 r"|(?:visa|processing|work permit|relocation|immigration|documentation|medical) (?:fee|charge)s?", re.I)),
]

# Abroad scope (2026-10-18): sponsorship and remote-eligibility lines sit near the end of a posting,
# past the 1,500 characters the fit step sees, so they are read here from the full body.
# Three states: visa_sponsorship (offered), no_sponsorship (explicit no / must already hold the right
# to work), or neither (not stated). An explicit no wins over an offer anywhere in the text.
VISA_NO = re.compile(
    r"(?:unable|not able|cannot|can't|can not|do not|don't|does not|doesn't|will not|won't|are not|is not|not)"
    r" (?:to )?(?:currently )?(?:offer(?:ing)?|provid(?:e|ing)|support(?:ing)?|sponsor(?:ing)?)?\s*(?:any )?(?:visa |work permit |employment )?sponsor"
    r"|sponsorship (?:is |will )?(?:not|n't) (?:be )?(?:available|offered|provided|possible|supported)"
    r"|\bno (?:visa |work permit )?sponsorship|without (?:the need for |requiring |needing )?(?:visa |current or future )?sponsorship"
    r"|(?:must|should|need to) (?:already )?(?:have|hold|possess|be) (?:the |a |full |valid |existing |current |unrestricted )*(?:right to work|work (?:authori[sz]ation|permit)|authori[sz]ed to work|eligib(?:le|ility) to work)"
    r"|(?:only|exclusively) (?:open to|consider) (?:candidates|applicants) (?:with|who have) (?:the )?(?:right|authori[sz]ation) to work"
    r"|not (?:be )?eligible for (?:[\w-]+ ){0,3}sponsorship", re.I)
VISA_YES = re.compile(
    r"visa sponsorship|sponsor(?:ship)? (?:for |of )?(?:your |a |the )?(?:work |employment )?(?:visa|permit)s?|(?:will|can|we) sponsor"
    r"|relocation (?:support|package|assistance|bonus)|relocate you|blue card|skilled worker (?:visa|sponsorship)"
    r"|(?:h-?1b|tier 2|ict|employment pass|critical skills|highly skilled migrant|kennismigrant) (?:visa |sponsorship|transfer|permit)", re.I)
REMOTE_ANYWHERE = re.compile(
    r"work from anywhere|remote[- ](?:first|friendly)?\s*(?:anywhere|worldwide|globally)|anywhere in the world|fully distributed"
    r"|(?:remote|open to candidates|hire|hiring) (?:in |from |across )?(?:any country|worldwide|globally|apac|asia|india)"
    r"|(?:based|located|living) (?:anywhere|in india|in apac)", re.I)
REMOTE_RESTRICT = re.compile(
    r"(?:must|should|need to|required to) (?:be )?(?:currently )?(?:based|located|resid(?:e|ing)|liv(?:e|ing)|reside) in"
    r"|(?:remote|open to candidates|candidates|applicants) (?:only )?(?:in|within|from|based in) (?:the )?"
    r"(?:us\b|usa|united states|uk\b|united kingdom|eu\b|european union|europe|canada|latam|emea|americas|germany|netherlands|ireland|poland|spain|portugal|australia)"
    r"|\b(?:us|uk|eu|emea|latam)[- ](?:based|only|residents?)|residents? of (?:the )?(?:us|uk|eu|canada)", re.I)
INDIA_OK = re.compile(r"\bindia\b|\bapac\b|\basia\b|anywhere|worldwide|any country", re.I)


# A posting written in another language (CHECK24's German-only "Softwareentwickler (m/w/d)", 2026-10-18)
# needs that language even when it never says so; the fit model missed it. Common-word count, not a detector.
EN_WORDS = re.compile(r"\b(?:the|and|with|you|we|for|our|your|will|are|to|of)\b", re.I)
OTHER_WORDS = re.compile(r"\b(?:und|der|die|das|mit|für|wir|ist|bei|een|het|en|van|voor|les|des|avec|vous|nous|y|con|para|los|las)\b", re.I)


def non_english(text: str) -> bool:
    other, en = len(OTHER_WORDS.findall(text)), len(EN_WORDS.findall(text))
    return other >= 15 and other > en


def abroad_flags(text: str) -> list[str]:
    """Sponsorship and remote-eligibility flags from the full posting body (see VISA_NO above)."""
    sents = _sentences(text)
    out = []
    no = any(VISA_NO.search(s) for s in sents)
    yes = any((m := VISA_YES.search(s)) and not NEGATED.search(s[: m.start()]) for s in sents)
    if no:
        out.append("no_sponsorship")
    elif yes:
        out.append("visa_sponsorship")
    if any(REMOTE_RESTRICT.search(s) and not INDIA_OK.search(s) for s in sents):
        out.append("remote_region_restricted")
    elif any(REMOTE_ANYWHERE.search(s) for s in sents):
        out.append("remote_anywhere")
    return out


# Employers' anti-fraud boilerplate ("we will never charge a registration fee") must not
# trip the fee flag - only a sentence that asks for money should.
NEGATED = re.compile(r"\b(never|not|no|won't|will not|do not|does not|don't|doesn't|without any)\b", re.I)


def _flag_hit(name: str, rx: re.Pattern, text: str) -> bool:
    if name != "fee_requested":
        return bool(rx.search(text))
    for s in _sentences(text):
        m = rx.search(s)
        if m and not NEGATED.search(s[: m.start()]):
            return True
    return False


def flags_for(job: dict, text: str) -> list[str]:
    f = [name for name, rx in FLAG_RULES if _flag_hit(name, rx, text)] + abroad_flags(text)
    if non_english(text):
        f.append("non_english_posting")
    url = job.get("url") or ""
    if re.search(r"(?:t\.me|telegram\.me|chat\.whatsapp\.com|wa\.me)/", url):
        f.append("telegram_or_whatsapp_link")
    return f


# ---------------------------------------------------------------------- detail

def fetch_detail(job: dict) -> dict:
    portal = job.get("portal", "")
    if portal in NEVER_FETCH or portal.startswith("email-"):
        return {"_skipped": "never fetched (alert-email source)"}
    cli = CLI.get(portal)
    if not cli:
        return {"_error": f"no detail CLI for portal {portal}"}
    ref = job.get("id") if portal in ("ats-search", "linkedin-search", "freehire-search", "instahyre-search") else job.get("url")
    if not ref and portal == "linkedin-search":  # stored seen_jobs entries carry the URL only
        m = re.search(r"(\d{8,})/?(?:\?.*)?$", job.get("url") or "")
        ref = m.group(1) if m else None
    if not ref and portal in ("ats-search", "freehire-search", "instahyre-search"):
        ref = job.get("url")
    if not ref:
        return {"_error": "no id/url"}
    try:
        r = subprocess.run(["bun", "run", cli, "detail", str(ref), "--format", "json"], cwd=ROOT, capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return {"_error": "timeout"}
    if r.returncode != 0:
        try:
            return {"_error": json.loads(r.stderr.strip().splitlines()[-1]).get("error", "detail failed")}
        except Exception:
            return {"_error": (r.stderr or "detail failed").strip()[:200]}
    try:
        d = json.loads(r.stdout)
    except json.JSONDecodeError:
        return {"_error": "unparseable detail output"}
    return d.get("result", d) if isinstance(d, dict) else {"_error": "unexpected detail shape"}


def enrich(job: dict) -> dict:
    d = fetch_detail(job)
    desc = re.sub(r"[ \t]+", " ", str(d.get("description") or ""))
    out = dict(job)
    out["experience"] = extract_experience(job.get("title", ""), desc, job.get("experience") if isinstance(job.get("experience"), str) else None)
    out["flags"] = flags_for(job, f"{job.get('title', '')}\n{desc}")
    active = d.get("isActive", d.get("active"))
    out["active"] = active if isinstance(active, bool) else None
    out["apply_type"] = d.get("applyType") if d.get("applyType") in ("easy_apply", "external") else None
    out["location"] = d.get("location") or job.get("location")
    out["deadline"] = d.get("deadline") or job.get("deadline")
    # The posting's own apply link (Weekday/Freehire mirrors point at the employer's ATS or
    # LinkedIn). pool_jobs.py store prefers it over the search URL when it is more direct.
    apply_url = d.get("applyUrl") or d.get("apply_url") or d.get("externalUrl")
    out["apply_url"] = apply_url if isinstance(apply_url, str) and apply_url.startswith("http") else None
    out["description"] = desc[:1500] or None
    out["detail_error"] = d.get("_error") or d.get("_skipped")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("file", nargs="?", help="JSON list of jobs (default: stdin)")
    ap.add_argument("--workers", type=int, default=4, help="parallel portals (default 4); calls within a portal stay sequential")
    args = ap.parse_args()
    jobs = json.loads(open(args.file, encoding="utf-8").read() if args.file else sys.stdin.read())
    if isinstance(jobs, dict):
        jobs = jobs.get("results") or jobs.get("jobs") or []

    # Each portal gets LANES[portal] workers (default 1); every lane paces its own calls sequentially.
    by_portal: dict[str, list[tuple[int, dict]]] = {}
    for i, j in enumerate(jobs):
        by_portal.setdefault(j.get("portal", ""), []).append((i, j))
    lanes = [items[k::LANES.get(p, 1)] for p, items in by_portal.items() for k in range(LANES.get(p, 1))]
    lanes = [l for l in lanes if l]
    results: list[dict | None] = [None] * len(jobs)

    def run_portal(items: list[tuple[int, dict]]) -> None:
        for i, j in items:
            results[i] = enrich(j)
            time.sleep(PACE.get(j.get("portal", ""), 0.2))

    with ThreadPoolExecutor(max_workers=max(args.workers, len(lanes), 1)) as ex:
        list(ex.map(run_portal, lanes))

    sys.stdout.reconfigure(encoding="utf-8")
    json.dump(results, sys.stdout, indent=2, ensure_ascii=False)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
