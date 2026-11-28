#!/usr/bin/env python3
"""Pool, dedupe, cross-listing-check and pre-filter /scrape results - and store them.

Replaces the ad-hoc pooling scripts /scrape used to rewrite every run (Steps 1-2
and 4 of job-scraper/SKILL.md), so every run dedupes and filters the same way.

  pool   python3 tools/pool_jobs.py pool --input linkedin-search=<dir>/li_*.json \\
             --input ats-search=<dir>/ats.json ... [--seen job_scraper/seen_jobs.json] \\
             [--filters .claude/skills/job-scraper/filters.json] --out <dir>/pool.json \\
             [--enrich-out <dir>/enrich_in.json]
  store  python3 tools/pool_jobs.py store --pool <dir>/pool.json [--enriched <dir>/enriched.json] \\
             [--fits <dir>/fits.json] --date YYYY-MM-DD [--seen job_scraper/seen_jobs.json]

pool:
  * loads every `results` array, tagging each posting with its portal
  * canonicalises URLs (drops utm_*/gh_src/trackingId/refId/fragments)
  * merges duplicates within the run by normalised company+title. The merged record
    keeps the **most direct URL**: employer ATS/careers (3) > job board (2) > mirror (1),
    from filters.json url_rank. Other URLs go to `alt_urls` and all portals are kept.
  * mass-posting: the same company+title in several cities becomes one record with `locations`
  * dedupes against seen_jobs.json by URL (incl. stored alt_urls) OR normalised
    company+title. When a seen job reappears with a MORE direct URL than the stored one,
    it is reported under `upgrades`.
  * cross-listing: the same normalised title+city from an agency-looking company and
    from another company is flagged (apply through ONE channel, preferably direct)
  * pre-filter with filters.json (title positive/negative, location allow-list).
    Rejects keep their reason.

store:
  writes every NEW record (candidate or filtered) to seen_jobs.json with the helper
  key from tools/job_key.py, applies URL upgrades (old URL kept in alt_urls), attaches
  alt_urls, and takes fit/status/experience from --fits and --enriched. A candidate
  with no fit is stored as fit=low/status=skipped. Existing entries are never
  deleted, and /rank fields are never touched.

Posting text is untrusted data - only pattern-matched, never followed.
"""

from __future__ import annotations

import argparse
import glob
import html
import json
import re
import sys
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from job_key import make_key, slugify  # noqa: E402

DEFAULT_SEEN = ROOT / "job_scraper" / "seen_jobs.json"
DEFAULT_FILTERS = ROOT / ".claude" / "skills" / "job-scraper" / "filters.json"

TRACKING_PARAMS = re.compile(r"^(utm_.*|gh_src|trackingid|refid|lipi|midtoken|midsig|trk|trkemail|eid|otptoken|src|xid|xp|alertid|source|ref)$", re.I)
COMPANY_SUFFIX = re.compile(r"-(inc|llc|ltd|pvt|private|limited|corp|corporation|co|technologies|technology|tech|solutions|software|systems|labs|india|group|global|services)\b")


# ------------------------------------------------------------------ normalise

def canonical_url(url: str) -> str:
    """Drop tracking params and fragments so the same posting compares equal across sources."""
    if not url:
        return ""
    try:
        p = urlsplit(url.strip())
    except ValueError:
        return url.strip()
    keep = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if not TRACKING_PARAMS.match(k)]
    return urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path.rstrip("/") or "/", urlencode(keep), ""))


def norm_company(company: str) -> str:
    s = slugify(company or "")
    prev = None
    while prev != s:
        prev, s = s, COMPANY_SUFFIX.sub("", s)
    # First two tokens: "zensar-technologies" / "zensar" and "kpmg-global-services" / "kpmg-ukraine" collapse enough,
    # while "palo-alto-networks" stays distinct from "palo-it".
    parts = [t for t in s.split("-") if t]
    return "-".join(parts[:2]) if parts else ""


def norm_title(title: str) -> str:
    t = html.unescape(title or "")
    t = re.sub(r"\((?:remote|hybrid|onsite|on-site|wfh|[^)]*\$[^)]*|[^)]*/hr)\)", " ", t, flags=re.I)  # "(Remote | $30-$100/hr)"
    return slugify(t)


def norm_key(company: str, title: str) -> tuple[str, str]:
    return norm_company(company), norm_title(title)


def city_of(location: str | None) -> str:
    loc = (location or "").lower()
    for c in ("bengaluru", "bangalore", "hyderabad", "pune", "mumbai", "chennai", "gurugram", "gurgaon", "noida", "delhi", "kolkata", "ahmedabad", "remote"):
        if c in loc:
            return {"bangalore": "bengaluru", "gurgaon": "gurugram"}.get(c, c)
    return ""


def url_rank(url: str, cfg: dict) -> int:
    host = urlsplit(url).netloc.lower() if url else ""
    r = cfg.get("url_rank", {})
    if any(h in host for h in r.get("mirror_hosts", [])):
        return 1
    if any(h in host for h in r.get("direct_hosts", [])):
        return 3
    if any(h in host for h in r.get("board_hosts", [])):
        return 2
    return 3 if host else 0  # unknown host = usually the employer's own careers domain


# -------------------------------------------------------------------- filters

def compile_kw(kw: str):
    k = kw.lower()
    if len(re.sub(r"[^a-z0-9]", "", k)) <= 3:
        rx = re.compile(r"(^|[^a-z0-9])" + re.escape(k.strip()) + r"([^a-z0-9]|$)", re.I)
        return lambda t: bool(rx.search(t))
    return lambda t: k in t.lower()


class Filters:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.pos = [(k, compile_kw(k)) for k in cfg.get("title_positive", [])]
        self.neg = [(k, compile_kw(k)) for k in cfg.get("title_negative", [])]
        self.loc = re.compile(cfg.get("location_allow_regex", "."), re.I)
        # "Germany (Remote)" matched the allow-list's "remote" (LinkedIn top-applicant list, 2026-10-06):
        # a location naming another country is out unless it also names an Indian place
        # ("London, UK; Bengaluru" stays). The Indian places are the allow-list minus its remote terms.
        self.loc_block = re.compile(cfg.get("location_block_regex", r"^\b$"), re.I)
        home = [t for t in cfg.get("location_allow_regex", "").split("|") if t not in ("remote", "work from home", "anywhere")]
        self.loc_home = re.compile("|".join(home) or r"^\b$", re.I)
        self.agency = re.compile(cfg.get("agency_company_regex", r"^\b$"), re.I)
        # Scope widened 2026-10-18 (user): jobs abroad with visa sponsorship and remote jobs workable
        # from India are in. The location string can't tell either ("Germany (Remote)" may still mean
        # "must live in Germany"), so with abroad_policy "tag" such postings stay candidates marked
        # abroad=True; enrich_jobs.py reads sponsorship / remote-eligibility from the full body and
        # gemini_tasks.py gates on those flags.
        self.abroad_tag = cfg.get("abroad_policy", "reject") == "tag"

    def reject_reason(self, rec: dict) -> str | None:
        t = rec["title"]
        if not any(m(t) for _, m in self.pos):
            return "title: no target keyword"
        hit = next((k for k, m in self.neg if m(t)), None)
        if hit:
            return f"title: excluded keyword '{hit.strip()}'"
        if self.is_abroad(rec) and not self.abroad_tag:
            locs = rec.get("locations") or [rec.get("location")]
            return f"location: outside target area ({(locs[0] or '')[:40]})"
        return None

    def is_abroad(self, rec: dict) -> bool:
        """True when no listed location is in India (or plain, country-less remote)."""
        locs = rec.get("locations") or [rec.get("location")]
        return bool(any(locs) and not any(l and self.loc.search(l) and (self.loc_home.search(l) or not self.loc_block.search(l)) for l in locs))

    def is_agency(self, company: str) -> bool:
        return bool(company and self.agency.search(company))


# ----------------------------------------------------------------------- pool

TRUNCATIONS: list[dict] = []  # filled by load_inputs: searches where the portal had more results than we fetched


def note_truncation(portal: str, f: str, data: dict, fetched: int) -> None:
    """Record a search whose portal-reported total exceeds what we fetched (fix 4, 2026-10-05).

    Sources: tools/run_portals.py writes meta {query, total, fetched, pages}; a raw CLI file
    has meta.total (freehire, ats-search) or nothing (LinkedIn/Instahyre never report a total,
    so a full last page is the only hint and is recorded as total=None, full_page=True)."""
    meta = data.get("meta") or {}
    total = meta.get("total")
    fetched = meta.get("fetched", fetched)
    full_last_page = meta.get("last_page_full")
    if isinstance(total, int) and total > fetched:
        TRUNCATIONS.append({"portal": portal, "query": meta.get("query") or Path(f).stem, "fetched": fetched, "total": total})
    elif total is None and full_last_page:
        TRUNCATIONS.append({"portal": portal, "query": meta.get("query") or Path(f).stem, "fetched": fetched, "total": None, "note": "last page was full - more pages exist"})


def load_inputs(specs: list[str]) -> list[dict]:
    out = []
    for spec in specs:
        portal, _, pattern = spec.partition("=")
        files = sorted(glob.glob(pattern)) if pattern else []
        if not files:
            print(f"warning: no files for {spec}", file=sys.stderr)
        for f in files:
            try:
                data = json.load(open(f, encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as e:
                print(f"warning: skipping {f}: {e}", file=sys.stderr)
                continue
            items = data if isinstance(data, list) else (data.get("results") or [])
            if isinstance(data, dict):
                note_truncation(portal, f, data, len(items))
            for r in items:
                if not isinstance(r, dict) or not r.get("url") or not r.get("title"):
                    continue
                out.append({
                    "portal": r.get("portal") or portal,
                    "id": str(r.get("id")) if r.get("id") is not None else None,
                    "title": html.unescape(str(r.get("title"))).strip(),
                    "company": (r.get("company") or "").strip(),
                    "location": r.get("location"),
                    "date": (r.get("date") or "")[:10] or None,
                    "url": r["url"],
                    "source": r.get("source") or ("email" if str(r.get("portal", portal)).startswith("email-") else "cli"),
                    **({"experience": r["experience"]} if isinstance(r.get("experience"), str) else {}),
                })
    return out


def merge_group(recs: list[dict], cfg: dict) -> dict:
    """Merge duplicate postings: most direct URL wins; keep every other URL, portal and city."""
    best = max(recs, key=lambda r: (url_rank(r["url"], cfg), r.get("date") or "", -len(r["url"])))
    merged = dict(best)
    urls = []
    for r in recs:
        cu = canonical_url(r["url"])
        if cu != canonical_url(best["url"]) and cu not in [canonical_url(u) for u in urls]:
            urls.append(r["url"])
    merged["alt_urls"] = urls
    merged["portals"] = sorted({r["portal"] for r in recs})
    merged["url_rank"] = url_rank(best["url"], cfg)
    locs = []
    for r in recs:
        if r.get("location") and r["location"] not in locs:
            locs.append(r["location"])
    merged["locations"] = locs
    dates = [r["date"] for r in recs if r.get("date")]
    merged["date"] = max(dates) if dates else None
    # Keep a detail-capable id from the best record, else any record that has one.
    if not merged.get("id") or merged["id"] == "None":
        merged["id"] = next((r["id"] for r in recs if r.get("id") and r["id"] != "None"), None)
    merged["detail_portal"] = best["portal"]
    return merged


def cmd_pool(a: argparse.Namespace) -> int:
    cfg = json.load(open(a.filters, encoding="utf-8"))
    flt = Filters(cfg)
    seen = json.load(open(a.seen, encoding="utf-8")).get("seen", {}) if Path(a.seen).exists() else {}

    seen_by_url: dict[str, str] = {}
    seen_by_norm: dict[tuple[str, str], str] = {}
    for key, v in seen.items():
        for u in [v.get("url", "")] + list(v.get("alt_urls", [])):
            if u:
                seen_by_url[canonical_url(u)] = key
        seen_by_norm.setdefault(norm_key(v.get("company", ""), v.get("title", "")), key)

    raw = load_inputs(a.input)

    # 1. Within-run duplicates: same normalised company+title (any city) -> one record.
    groups: dict[tuple[str, str], list[dict]] = {}
    for r in raw:
        groups.setdefault(norm_key(r["company"], r["title"]), []).append(r)
    # Same canonical URL under different titles (rare) also merges.
    records = [merge_group(g, cfg) for g in groups.values()]

    new, dups, upgrades = [], [], []
    for rec in records:
        urls = [rec["url"]] + rec["alt_urls"]
        hit = next((seen_by_url[canonical_url(u)] for u in urls if canonical_url(u) in seen_by_url), None)
        hit = hit or seen_by_norm.get(norm_key(rec["company"], rec["title"]))
        if hit:
            stored = seen[hit]
            dups.append({"key": hit, "title": rec["title"], "company": rec["company"], "urls": urls})
            new_urls = [u for u in urls if canonical_url(u) not in {canonical_url(x) for x in [stored.get("url", "")] + stored.get("alt_urls", [])}]
            if url_rank(rec["url"], cfg) > url_rank(stored.get("url", ""), cfg) or new_urls:
                upgrades.append({"key": hit, "better_url": rec["url"] if url_rank(rec["url"], cfg) > url_rank(stored.get("url", ""), cfg) else None, "add_alt_urls": new_urls})
            continue
        new.append(rec)

    # 2. Cross-listings among NEW records: same title+city, different companies, one looks like an agency.
    by_title: dict[tuple[str, str], list[dict]] = {}
    for rec in new:
        by_title.setdefault((norm_title(rec["title"]), city_of(rec.get("location"))), []).append(rec)
    cross = []
    for (t, city), recs in by_title.items():
        companies = {norm_company(r["company"]) for r in recs}
        if len(companies) < 2:
            continue
        agencies = [r for r in recs if flt.is_agency(r["company"])]
        if not agencies:
            continue
        direct = [r for r in recs if not flt.is_agency(r["company"])]
        for r in agencies:
            r["cross_listing"] = {"likely_employer": [d["company"] for d in direct], "note": "agency re-post - apply through ONE channel, preferably direct"}
        for d in direct:
            d["cross_listing"] = {"agency_copies": [r["company"] for r in agencies]}
        cross.append({"title": recs[0]["title"], "city": city or None, "companies": sorted({r["company"] for r in recs})})
    # Agency posting with no direct counterpart in this run: still worth a note.
    for rec in new:
        if flt.is_agency(rec["company"]) and "cross_listing" not in rec:
            rec["agency"] = True

    # 3. Pre-filter.
    candidates, filtered = [], []
    for rec in new:
        why = flt.reject_reason(rec)
        if not why and flt.is_abroad(rec):
            rec = {**rec, "abroad": True}
        (filtered if why else candidates).append({**rec, **({"reject_reason": why} if why else {})})

    pool = {
        "meta": {
            "raw": len(raw), "merged": len(records), "duplicates_of_seen": len(dups), "new": len(new),
            "candidates": len(candidates), "abroad_candidates": sum(1 for c in candidates if c.get("abroad")), "filtered_out": len(filtered), "upgrades": len(upgrades),
            "cross_listings": len(cross), "by_portal": {p: sum(1 for r in raw if r["portal"] == p) for p in sorted({r["portal"] for r in raw})},
            "truncated_searches": TRUNCATIONS,
        },
        "candidates": candidates, "filtered": filtered, "duplicates": dups, "upgrades": upgrades, "cross_listings": cross,
    }
    Path(a.out).write_text(json.dumps(pool, indent=2, ensure_ascii=False), encoding="utf-8")
    if a.enrich_out:
        enrich = [{"portal": c["detail_portal"], "id": c.get("id"), "url": c["url"], "title": c["title"], "company": c["company"],
                   "location": c.get("location"), **({"abroad": True} if c.get("abroad") else {}),
                   **({"experience": c["experience"]} if c.get("experience") else {})} for c in candidates]
        Path(a.enrich_out).write_text(json.dumps(enrich, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(pool["meta"], indent=2))
    return 0


# ---------------------------------------------------------------------- store

def cmd_store(a: argparse.Namespace) -> int:
    pool = json.load(open(a.pool, encoding="utf-8"))
    db = json.load(open(a.seen, encoding="utf-8")) if Path(a.seen).exists() else {"seen": {}}
    seen = db.setdefault("seen", {})
    enriched = {e["url"]: e for e in (json.load(open(a.enriched, encoding="utf-8")) if a.enriched else []) if isinstance(e, dict)}
    fits = json.load(open(a.fits, encoding="utf-8")) if a.fits else {}  # {url: "high"|"medium"|"low"} or {url: {"fit":..,"status":..}}

    cfg = json.load(open(a.filters, encoding="utf-8"))
    added = upgraded = alts = 0
    for up in pool.get("upgrades", []):
        v = seen.get(up["key"])
        if not v:
            continue
        v.setdefault("alt_urls", [])
        if up.get("better_url") and canonical_url(up["better_url"]) != canonical_url(v.get("url", "")):
            if v.get("url") and v["url"] not in v["alt_urls"]:
                v["alt_urls"].append(v["url"])
            v["url"] = up["better_url"]
            upgraded += 1
        for u in up.get("add_alt_urls", []):
            if u != v.get("url") and u not in v["alt_urls"]:
                v["alt_urls"].append(u)
                alts += 1

    for rec in pool.get("candidates", []) + pool.get("filtered", []):
        key = make_key(rec["company"], rec["title"], rec["url"])
        if key in seen:
            continue
        f = fits.get(rec["url"])
        if isinstance(f, str):
            f = {"fit": f}
        f = f or {}
        is_cand = "reject_reason" not in rec
        e = enriched.get(rec["url"], {})
        url, alt = rec["url"], list(rec.get("alt_urls") or [])
        # Direct link first: a mirror's detail page often names the employer's own apply URL.
        ap = e.get("apply_url")
        if ap and canonical_url(ap) != canonical_url(url) and url_rank(ap, cfg) > url_rank(url, cfg):
            alt = [url] + [u for u in alt if canonical_url(u) != canonical_url(ap)]
            url = ap
        entry = {
            "title": rec["title"], "company": rec["company"], "url": url,
            "first_seen": a.date, "posted_date": rec.get("date"), "deadline": e.get("deadline"),
            "fit": f.get("fit") or "low",
            "status": f.get("status") or ("new" if f.get("fit") in ("high", "medium") else "skipped"),
            "portal": rec.get("detail_portal") or rec.get("portal"),
            "source": rec.get("source") or "cli",
        }
        if alt:
            entry["alt_urls"] = alt
        if rec.get("portals") and len(rec["portals"]) > 1:
            entry["portals"] = rec["portals"]
        if len(rec.get("locations") or []) > 1:
            entry["locations"] = rec["locations"]
        if (e.get("experience") or {}).get("min") is not None:
            entry["experience_min"] = e["experience"]["min"]
        if e.get("flags"):
            entry["flags"] = e["flags"]
        if rec.get("cross_listing"):
            entry["cross_listing"] = rec["cross_listing"]
        if rec.get("abroad"):
            entry["abroad"] = True
        if not is_cand:
            entry["skip_reason"] = rec["reject_reason"]
        if e.get("active") is False:
            entry["status"] = "expired"
        seen[key] = entry
        added += 1

    Path(a.seen).write_text(json.dumps(db, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"added": added, "url_upgrades": upgraded, "alt_urls_attached": alts, "total_seen": len(seen)}))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pool", help="pool + dedupe + cross-list + pre-filter")
    p.add_argument("--input", action="append", required=True, help="portal=glob, e.g. linkedin-search=run/li_*.json (repeatable)")
    p.add_argument("--seen", default=str(DEFAULT_SEEN))
    p.add_argument("--filters", default=str(DEFAULT_FILTERS))
    p.add_argument("--out", required=True)
    p.add_argument("--enrich-out", help="also write the candidate list in tools/enrich_jobs.py input shape")
    s = sub.add_parser("store", help="write a pooled run into seen_jobs.json")
    s.add_argument("--pool", required=True)
    s.add_argument("--enriched")
    s.add_argument("--fits", help='JSON {url: "high"|"medium"|"low"} or {url: {"fit":..,"status":..}}')
    s.add_argument("--date", required=True)
    s.add_argument("--seen", default=str(DEFAULT_SEEN))
    s.add_argument("--filters", default=str(DEFAULT_FILTERS))
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    return cmd_pool(a) if a.cmd == "pool" else cmd_store(a)


if __name__ == "__main__":
    sys.exit(main())
