#!/usr/bin/env python3
"""Run every enabled portal CLI search for /scrape, reading several pages per query.

Usage:
  python3 tools/run_portals.py <run_dir> [--config .claude/skills/job-scraper/portal_queries.json]
                               [--jobage N] [--only linkedin-search,ats-search] [--workers 8]
                               [--retry-failed]

Exit codes: 0 all queries ran; 2 some files still failed on network errors (listed under
"failed"; rerun with --retry-failed before pooling); 3 offline at start (nothing was run).

Writes one JSON file per query into <run_dir> (li_01.json, fh_01.json, ih_01.json, wk_01.json,
ats.json), each shaped like the CLI output plus a meta block that tools/pool_jobs.py reads for
truncation reporting:
  {"meta": {"portal", "query", "pages", "fetched", "total", "last_page_full"}, "results": [...]}

Why (2026-10-05): one page per query read 25 of 1,760 freehire matches and 10 LinkedIn
results, so Atlassian's Software Engineer (REQ-2026-3288) never reached the pool. Paging stops
early when a page comes back short or adds nothing new. Portals with `enabled: false` in their
SKILL.md frontmatter are skipped.

Why retries (2026-10-19): a DNS outage mid-run (getaddrinfo ENOTFOUND, timeouts) emptied 32 of 54
query files, including every ATS board, Instahyre and Weekday query. The runner exited 0 and the
half-empty run went on to pool, fit and seen-marking. Network errors now retry with backoff,
and whatever still fails is listed and exits 2 so the run is completed before pooling.
"""
from __future__ import annotations

import argparse
import json
import re
import contextlib
import socket
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / ".claude/skills/job-scraper/portal_queries.json"
PREFIX = {"linkedin-search": "li", "freehire-search": "fh", "instahyre-search": "ih", "weekday-search": "wk"}


def enabled(portal: str) -> bool:
    skill = ROOT / ".agents/skills" / portal / "SKILL.md"
    if not skill.exists():
        return False
    m = re.search(r"^enabled:\s*(\w+)", skill.read_text(encoding="utf-8"), re.M)
    return not (m and m.group(1).lower() == "false")


def cli(portal: str, args: list[str]) -> dict:
    cmd = ["bun", "run", f".agents/skills/{portal}/cli/src/cli.ts", *args, "--format", "json"]
    # Redirect stdout to a file, not a pipe: the CLIs exit right after process.stdout.write and a
    # pipe loses everything past 64 KB (freehire pages of 100 results arrived cut at char 65,536).
    with tempfile.TemporaryFile(mode="w+", encoding="utf-8") as fh:
        p = subprocess.run(cmd, cwd=ROOT, stdout=fh, stderr=subprocess.PIPE, text=True, timeout=600)
        if p.returncode != 0:
            raise RuntimeError(p.stderr.strip()[:300] or f"exit {p.returncode}")
        fh.seek(0)
        return json.loads(fh.read())


# Per-portal concurrency caps. LinkedIn's guest search answers 429 when 8 queries run at once
# (2026-10-05: 2 of 16 queries lost); the other portals take full parallelism.
LIMITS = {"linkedin-search": threading.Semaphore(2)}
_NOLIMIT = contextlib.nullcontext()

# Transient network failures worth retrying (DNS drop, timeouts, resets, upstream 5xx).
NET_ERR = re.compile(r"ENOTFOUND|EAI_AGAIN|timed out|ETIMEDOUT|ECONNRESET|ECONNREFUSED|ENETUNREACH|"
                     r"socket hang up|fetch failed|could not reach|\b50[234]\b", re.I)
NET_BACKOFF = [15, 45]  # seconds before the 2nd and 3rd attempt
PREFLIGHT_HOSTS = ["www.linkedin.com", "boards-api.greenhouse.io", "freehire.me"]


def is_net_error(msg: str) -> bool:
    return bool(NET_ERR.search(msg or ""))


def online(hosts: list[str] = PREFLIGHT_HOSTS) -> bool:
    """True when at least one portal host resolves; a full DNS outage fails every query."""
    for h in hosts:
        try:
            socket.getaddrinfo(h, 443)
            return True
        except OSError:
            continue
    return False


def paged(portal: str, base: list[str], page_size: int, pages: int, query: str) -> dict:
    results, seen, total, last_full, read, errors = [], set(), None, False, 0, []
    for page in range(1, pages + 1):
        data = None
        for attempt in range(len(NET_BACKOFF) + 1):
            try:
                with LIMITS.get(portal, _NOLIMIT):
                    data = cli(portal, [*base, "--page", str(page)])
                break
            except Exception as e:  # keep earlier pages; report the failure
                if attempt == 0 and "429" in str(e):
                    time.sleep(30)  # rate-limited: back off once, then give up on this query
                    continue
                if attempt < len(NET_BACKOFF) and is_net_error(str(e)):
                    time.sleep(NET_BACKOFF[attempt])
                    continue
                errors.append(f"page {page}: {e}")
                break
        if data is None:
            break
        read = page
        meta = data.get("meta") or {}
        if isinstance(meta.get("total"), int):
            total = meta["total"]
        batch = data.get("results") or []
        fresh = [r for r in batch if r.get("url") and r["url"] not in seen]
        seen.update(r["url"] for r in fresh)
        results.extend(fresh)
        last_full = len(batch) >= page_size
        if not last_full or not fresh or (total is not None and len(results) >= total):
            break
    meta = {"portal": portal, "query": query, "pages": read, "fetched": len(results), "total": total,
            "last_page_full": last_full and (total is None or len(results) < total)}
    if errors:
        meta["errors"] = errors
    return {"meta": meta, "results": results}


def jobs(cfg: dict, jobage: int, only: set[str] | None):
    for portal, pc in cfg["portals"].items():
        if (only and portal not in only) or not enabled(portal):
            continue
        if portal == "ats-search":
            # One location (India config) writes ats.json; a "locations" list (global config) writes ats_NN.json.
            locs = pc.get("locations") or [pc["location"]]
            for i, loc in enumerate(locs, 1):
                base = ["search", "-q", pc["query"], "-x", pc["exclude"], "-l", loc, "--jobage", str(jobage), "--all"]
                yield portal, ("ats.json" if len(locs) == 1 else f"ats_{i:02d}.json"), lambda base=base, loc=loc: _ats(base, loc)
            continue
        size, pages = pc["page_size"], pc["pages"]
        if portal == "linkedin-search":
            # "searches" pairs a query with its own location (global config: sponsorship queries per country).
            pairs = [(q, pc.get("location"), None) for q in pc.get("queries", [])] + [(s["query"], s["location"], s.get("remote")) for s in pc.get("searches", [])]
            specs = [(f"{q} @ {loc}" + (f" [{rm}]" if rm else ""), ["search", "-q", q, "-l", loc, "--jobage", str(jobage)] + (["--remote", rm] if rm else []))
                     for q, loc, rm in pairs]
        elif portal == "freehire-search":
            specs = []
            for s in pc["searches"]:
                b = ["search", "-q", s["query"], "--country", pc["country"], "--jobage", str(jobage), "--limit", str(size), "--no-description"]
                if s.get("category"):
                    b += ["--category", s["category"]]
                specs.append((s["query"] + (f" [{s['category']}]" if s.get("category") else ""), b))
        elif portal == "instahyre-search":  # no posting dates: rely on seen_jobs dedup
            specs = [(q, ["search", "-q", q, "--years", str(pc["years"])]) for q in pc["queries"]]
        elif portal == "weekday-search":
            specs = [(q, ["search", "-q", q, "--jobage", str(jobage), "--limit", str(size)]) for q in pc["queries"]]
        else:
            continue
        for i, (q, base) in enumerate(specs, 1):
            yield portal, f"{PREFIX[portal]}_{i:02d}.json", (lambda portal=portal, base=base, q=q, size=size, pages=pages: paged(portal, base, size, pages, q))


def _ats_net_failed(data: dict) -> bool:
    """Most boards failed on network errors: the call saw an outage, not real board errors."""
    errs = [e for e in (data.get("meta") or {}).get("errors") or [] if isinstance(e, dict)]
    if not errs:
        return False
    companies = (data.get("meta") or {}).get("companies") or len(errs) or 1
    net = sum(1 for e in errs if is_net_error(e.get("error", "") if isinstance(e, dict) else str(e)))
    return net * 2 > companies


def _ats(base: list[str], loc: str = "India") -> dict:
    # one call (--all) returns every tracked board's filtered postings; without it the CLI pages at 50
    for attempt in range(len(NET_BACKOFF) + 1):
        data = cli("ats-search", base)
        if attempt == len(NET_BACKOFF) or not _ats_net_failed(data):
            break
        time.sleep(NET_BACKOFF[attempt])
    meta = data.get("meta") or {}
    data["meta"] = {**meta, "portal": "ats-search", "query": f"tracked company boards @ {loc}", "fetched": len(data.get("results") or [])}
    if _ats_net_failed(data):
        data["meta"]["net_failed"] = True
    return data


def net_failed(meta: dict) -> bool:
    """A file whose results were lost to network errors (rerun it), not a legitimately empty query."""
    if meta.get("net_failed") or _ats_net_failed({"meta": meta}):
        return True
    if meta.get("error"):
        return is_net_error(meta["error"])
    return any(is_net_error(e) for e in meta.get("errors") or [] if isinstance(e, str))


def failed_files(run_dir: Path) -> set[str]:
    out = set()
    for f in run_dir.glob("*.json"):
        try:
            meta = json.loads(f.read_text(encoding="utf-8")).get("meta") or {}
        except (OSError, ValueError, AttributeError):
            continue
        if meta.get("portal") and net_failed(meta):
            out.add(f.name)
    return out


LAST_RUN = ROOT / "job_scraper" / "last_scrape.json"


def auto_jobage() -> int | None:
    """Days since the last complete scrape + 1 day overlap, clamped to 2..14 (2026-11-28).

    A fixed 7 re-fetched ~5 days of already-seen postings on the every-2-days cadence: freehire alone
    returned 13k rows per run (2,500 cap hit on three queries). Falls back to the newest dated run dir."""
    last = None
    try:
        last = date.fromisoformat(json.loads(LAST_RUN.read_text())["date"])
    except (OSError, ValueError, KeyError):
        runs = ROOT / "job_scraper" / "runs"
        for d in runs.glob("*") if runs.exists() else []:
            m = re.fullmatch(r"(?:auto_)?(\d{4})-?(\d{2})-?(\d{2})\w*", d.name)
            if m and (d / "pool.json").exists():
                last = max(filter(None, [last, date(*map(int, m.groups()))]))
    if last is None:
        return None
    return max(2, min(14, (date.today() - last).days + 1))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_dir")
    ap.add_argument("--config", default=str(DEFAULT_CONFIG))
    ap.add_argument("--jobage", type=int)
    ap.add_argument("--only", help="comma-separated portal names")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--retry-failed", action="store_true",
                    help="rerun only the files in run_dir that failed on network errors")
    a = ap.parse_args()
    cfg = json.loads(Path(a.config).read_text(encoding="utf-8"))
    jobage = a.jobage or auto_jobage() or cfg.get("jobage_days", 7)
    out = Path(a.run_dir)
    out.mkdir(parents=True, exist_ok=True)
    only = set(a.only.split(",")) if a.only else None
    tasks = list(jobs(cfg, jobage, only))
    if a.retry_failed:
        todo = failed_files(out)
        tasks = [t for t in tasks if t[1] in todo]
    if tasks and not online():
        print(json.dumps({"error": "offline: no portal host resolves (DNS); nothing was run", "run_dir": str(out)}))
        return 3

    def run(t):
        portal, name, fn = t
        try:
            data = fn()
        except Exception as e:
            data = {"meta": {"portal": portal, "error": str(e)[:300]}, "results": []}
        (out / name).write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
        return portal, name, data["meta"]

    summary: dict[str, dict] = {}
    failed: list[str] = []
    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        for portal, name, meta in ex.map(run, tasks):
            if net_failed(meta):
                failed.append(name)
            s = summary.setdefault(portal, {"files": 0, "fetched": 0, "errors": 0, "truncated": 0})
            s["files"] += 1
            s["fetched"] += meta.get("fetched", 0)
            s["errors"] += 1 if (meta.get("error") or meta.get("errors")) else 0
            t = meta.get("total")
            s["truncated"] += 1 if ((isinstance(t, int) and t > meta.get("fetched", 0)) or meta.get("last_page_full")) else 0
    report = {"jobage": jobage, "run_dir": str(out), "portals": summary}
    if a.retry_failed:
        report["retried"] = len(tasks)
    if failed:
        report["failed"] = sorted(failed)
        report["next"] = "network errors: rerun with --retry-failed before pooling"
    elif not only and tasks:
        LAST_RUN.write_text(json.dumps({"date": date.today().isoformat(), "jobage": jobage, "run_dir": str(out)}))
    print(json.dumps(report, indent=2))
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
