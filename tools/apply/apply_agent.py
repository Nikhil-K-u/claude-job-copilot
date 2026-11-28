#!/usr/bin/env python3
# =============================================================================
# Apply agent: drives a live Chrome (with the page-digest extension) to apply
# to one job URL.
#
# Flow per URL:
#   1. Open the job page in a new Chrome tab via CDP.
#   2. Run window.__digest() to get the page state + form fields.
#   3. If state == "captcha": log, skip (reCAPTCHA can't be automated).
#   4. Otherwise run window.__autofill() to fill every fillable field.
#   5. Run window.__formStatus() to see remaining empty required fields.
#   6. If blocked -> ask (leave unapplied). Otherwise click Submit via __act.
#   7. Digest again to confirm success or error; record outcome.
#
# All browser I/O goes through Chrome DevTools Protocol (WebSocket 127.0.0.1:9222).
# Never types passwords, OTPs, or solves CAPTCHAs.
#
# Usage:
#   python3 tools/apply/apply_agent.py <job-url> [--source LinkedIn]
# =============================================================================
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import websockets

ROOT = Path(__file__).resolve().parents[2]
SYS_PATH = str(ROOT)
if SYS_PATH not in sys.path:
    sys.path.insert(0, SYS_PATH)

HOST = "127.0.0.1"
CDP_PORT = 9222
WAIT_FOR_DIGEST = 30
WAIT_FOR_AUTOFILL = 45


# --------------------------------------------------------------------------- CDW helper
class Chrome:
    """Minimal CDP client over websockets."""

    def __init__(self, host: str = HOST, port: int = CDP_PORT):
        self.base = f"http://{host}:{port}"
        self._ws = None
        self._id = 0

    def _list_tabs(self):
        with urllib.request.urlopen(f"{self.base}/json/list", timeout=10) as r:
            return json.load(r)

    async def connect(self):
        tabs = await asyncio.to_thread(self._list_tabs)
        if not tabs:
            raise RuntimeError("no Chrome tabs open; open a blank tab first")
        # Prefer an existing blank/about:blank tab, else use the first.
        target = None
        for t in tabs:
            if t.get("type") == "page":
                target = t
                break
        if not target:
            raise RuntimeError("no page target available")
        ws_url = target["webSocketDebuggerUrl"]
        self._ws = await websockets.connect(ws_url, open_timeout=20)

    async def close(self):
        if self._ws:
            await self._ws.close()
            self._ws = None

    async def send(self, method, params=None, timeout=30):
        self._id += 1
        msg = {"id": self._id, "method": method, "params": params or {}}
        await self._ws.send(json.dumps(msg))
        deadline = time.time() + timeout
        while True:
            remaining = deadline - time.time()
            if remaining <= 0:
                raise TimeoutError(f"CDP {method} timed out")
            try:
                raw = await asyncio.wait_for(self._ws.recv(), timeout=remaining)
            except asyncio.TimeoutError:
                continue
            ev = json.loads(raw)
            if ev.get("id") == self._id:
                if "error" in ev:
                    raise RuntimeError(f"CDP {method} error: {ev['error']}")
                return ev.get("result", {})

    async def page_navigate(self, url: str):
        # Ensure the target page is focused and ready.
        await self.send("Page.enable")
        await self.send("Runtime.enable")
        await self.send("Page.navigate", {"url": url})
        # Wait for load event.
        deadline = time.time() + 30
        while time.time() < deadline:
            raw = await asyncio.wait_for(self._ws.recv(), timeout=5)
            ev = json.loads(raw)
            if ev.get("method") == "Page.loadEventFired":
                return

    async def js(self, expression: str, timeout=30):
        """Evaluate JS in the page context, return the parsed result."""
        res = await self.send(
            "Runtime.evaluate",
            {
                "expression": expression,
                "returnByValue": True,
                "awaitPromise": True,
                "userGesture": True,
            },
            timeout=timeout,
        )
        if res.get("exceptionDetails"):
            raise RuntimeError(f"JS exception: {res['exceptionDetails']}")
        return res.get("result", {}).get("value")


# --------------------------------------------------------------------------- outcome tracking
def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_seen(seen_path: Path) -> dict:
    try:
        return json.loads(seen_path.read_text())
    except (OSError, json.JSONDecodeError):
        return {"seen": {}}


def find_job(seen: dict, url: str) -> tuple[str, dict] | None:
    for key, job in seen.get("seen", {}).items():
        if job.get("url") == url or url in (job.get("alt_urls") or []):
            return key, job
    return None


def append_tracker(tracker_path: Path, row: dict):
    """Append one application row to job_search_tracker.csv."""
    import csv

    header = [
        "date", "company", "sector", "role", "role_type", "channel", "status",
        "contact_person", "fit_rating", "notes", "cv_file", "cover_letter_file",
        "source", "deadline",
    ]
    exists = tracker_path.exists()
    with tracker_path.open("a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=header)
        if not exists:
            w.writeheader()
        w.writerow({k: row.get(k, "") for k in header})


# --------------------------------------------------------------------------- main apply flow
async def apply_one(chrome: Chrome, url: str, source: str = "", dry_run: bool = False) -> dict:
    """Apply to a single job URL. Returns an outcome dict."""
    outcome = {
        "url": url,
        "source": source,
        "started": now_iso(),
        "state": None,
        "filled": 0,
        "failed": [],
        "ask": [],
        "left": [],
        "captcha": False,
        "submitted": False,
        "error": None,
        "finished": None,
    }

    try:
        await chrome.page_navigate(url)
        await asyncio.sleep(2)  # let the page settle + extension inject collect.js

        # Step 1: digest the page.
        digest = await chrome.js("window.__digest('Describe the current application step and what is needed to progress.')", timeout=WAIT_FOR_DIGEST)
        digest = json.loads(digest) if isinstance(digest, str) else digest
        outcome["state"] = digest.get("state")

        # reCAPTCHA / blocker detection.
        if digest.get("state") == "captcha" or any("captcha" in s.lower() for s in digest.get("suspicious", [])):
            outcome["captcha"] = True
            outcome["error"] = "reCAPTCHA detected - cannot automate"
            outcome["finished"] = now_iso()
            return outcome

        # Step 2: autofill.
        expected = ""
        try:
            from tools.page_digest.form_facts import identity as _ident
            expected = _ident().get("expected_ctc", "")
        except Exception:
            pass
        autofill_opts = {"source": source or "", "expected": expected, "wait": WAIT_FOR_AUTOFILL}
        filled_report = await chrome.js(
            f"window.__autofill({json.dumps(autofill_opts)})", timeout=WAIT_FOR_AUTOFILL + 10
        )
        filled_report = json.loads(filled_report) if isinstance(filled_report, str) else filled_report

        if filled_report.get("error"):
            outcome["error"] = filled_report["error"]
            outcome["finished"] = now_iso()
            return outcome

        outcome["filled"] = filled_report.get("filled", 0)
        outcome["failed"] = filled_report.get("failed", [])
        outcome["ask"] = filled_report.get("ask", [])
        outcome["left"] = filled_report.get("empty_required", [])
        outcome["widgets"] = filled_report.get("widgets", [])

        # Step 3: check remaining required fields.
        status = await chrome.js("window.__formStatus()", timeout=30)
        status = json.loads(status) if isinstance(status, str) else status
        empty_required = status.get("empty_required", [])
        if empty_required and not dry_run:
            outcome["error"] = f"{len(empty_required)} required fields still empty"
            outcome["left"] = empty_required
            outcome["finished"] = now_iso()
            return outcome

        # Step 4: find and click Submit / Next / Review.
        actions = digest.get("actions", [])
        submit_cid = None
        for act in actions:
            label = (act.get("label") or "").lower()
            if any(k in label for k in ("submit", "review", "next", "apply", "done")):
                submit_cid = act.get("cid")
                break

        if submit_cid and not dry_run:
            click_res = await chrome.js(f"window.__act('{submit_cid}', 'click')", timeout=30)
            outcome["clicked"] = str(click_res)
            # Digest again to see if submission succeeded.
            await asyncio.sleep(3)
            digest2 = await chrome.js(
                "window.__digest('Did the application submit successfully? Report confirmation or errors.')",
                timeout=WAIT_FOR_DIGEST,
            )
            digest2 = json.loads(digest2) if isinstance(digest2, str) else digest2
            outcome["post_submit_state"] = digest2.get("state")
            outcome["post_submit_notes"] = digest2.get("notes", [])
            outcome["post_submit_errors"] = digest2.get("errors", [])
            if digest2.get("state") in ("confirmation", "closed", "other"):
                outcome["submitted"] = True
            outcome["finished"] = now_iso()
        else:
            outcome["error"] = "no submit button found or dry run"
            outcome["finished"] = now_iso()

    except Exception as e:
        outcome["error"] = str(e)
        outcome["finished"] = now_iso()

    return outcome


async def main():
    ap = argparse.ArgumentParser(description="Apply to one job via Chrome + page digest")
    ap.add_argument("url", help="Job application URL")
    ap.add_argument("--source", default="", help="Portal source label (e.g. LinkedIn)")
    ap.add_argument("--dry-run", action="store_true", help="Fill but do not click submit")
    ap.add_argument("--seen", default=str(ROOT / "job_scraper" / "seen_jobs.json"))
    ap.add_argument("--tracker", default=str(ROOT / "job_search_tracker.csv"))
    args = ap.parse_args()

    chrome = Chrome()
    try:
        await chrome.connect()
        outcome = await apply_one(chrome, args.url, source=args.source, dry_run=args.dry_run)
    finally:
        await chrome.close()

    print(json.dumps(outcome, indent=1))

    # Record in tracker.
    seen = load_seen(Path(args.seen))
    job = find_job(seen, args.url)
    company = (job[1].get("company") if job else "") or ""
    title = (job[1].get("title") if job else "") or ""
    status = "applied" if outcome.get("submitted") else (
        "captcha" if outcome.get("captcha") else "blocked" if outcome.get("error") else "filled"
    )
    notes = outcome.get("error") or ""
    if outcome.get("left"):
        notes += " | empty: " + "; ".join(outcome["left"][:5])
    row = {
        "date": now_iso()[:10],
        "company": company,
        "sector": "",
        "role": title,
        "role_type": "",
        "channel": args.source or "direct",
        "status": status,
        "contact_person": "",
        "fit_rating": "",
        "notes": notes,
        "cv_file": "",
        "cover_letter_file": "",
        "source": args.url,
        "deadline": "",
    }
    append_tracker(Path(args.tracker), row)
    print(f"[apply] {status} -> {args.url}")


if __name__ == "__main__":
    asyncio.run(main())
