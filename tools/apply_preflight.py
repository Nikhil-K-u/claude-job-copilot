#!/usr/bin/env python3
"""Pre-flight a batch of jobs before spawning apply subagents: one line per URL.

    python3 tools/apply_preflight.py <url-or-linkedin-id> [...]

LinkedIn jobs are checked through the guest `linkedin-search detail` call (no browser):
  CLOSED      no longer accepting applications - record as closed, spawn nothing
  EASY_APPLY  spawn easy-apply
  EXTERNAL    spawn portal-apply (it follows LinkedIn's Apply button)
  UNKNOWN     detail failed or no apply marker - spawn easy-apply, which re-checks in Chrome
Other URLs print PORTAL (spawn portal-apply directly).

Why (2026-10-06): routing in the browser cost a whole subagent spawn (~50K tokens before its
first action) for each job that came back CLOSED or EXTERNAL; several jobs needed two spawns,
and some spawns only found the job closed.
"""
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLI = ROOT / ".agents/skills/linkedin-search/cli/src/cli.ts"


def linkedin_id(ref: str) -> str | None:
    if re.fullmatch(r"\d{6,}", ref):
        return ref
    if "linkedin.com" not in ref:
        return None
    m = re.search(r"currentJobId=(\d{6,})", ref) or re.search(r"/jobs/view/(?:[^/?]*-)?(\d{6,})", ref)
    return m.group(1) if m else None


def check(ref: str) -> str:
    jid = linkedin_id(ref)
    if not jid:
        return "PORTAL"
    try:
        p = subprocess.run(["bun", "run", str(CLI), "detail", jid, "--format", "json"],
                           capture_output=True, text=True, timeout=60)
        d = json.loads(p.stdout)
    except (subprocess.TimeoutExpired, json.JSONDecodeError, OSError):
        return "UNKNOWN"
    if d.get("isActive") is False:
        return "CLOSED"
    return {"easy_apply": "EASY_APPLY", "external": "EXTERNAL"}.get(d.get("applyType"), "UNKNOWN")


def main() -> int:
    refs = sys.argv[1:]
    if not refs:
        print(__doc__)
        return 1
    for i, ref in enumerate(refs):
        if i and linkedin_id(ref):
            time.sleep(1.0)  # same pacing as enrich_jobs for LinkedIn
        print(f"{check(ref):10} {ref}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
