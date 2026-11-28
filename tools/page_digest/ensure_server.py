#!/usr/bin/env python3
"""Start the page digest server in the background unless it is already answering /health.

On 2026-10-05 the server was down for a whole apply session, so no form went through Gemini and
Claude read every field itself at full context. vet_url.py calls ensure() before every vetting run,
so the server is up before any page is opened. Prints one status line; exit 0 when the server is up.
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import time
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
HEALTH = "http://127.0.0.1:8765/health"
LOG = HERE / "server.log"  # gitignored next to digest_log.jsonl


def healthy(timeout: float = 1.0) -> bool:
    try:
        with urllib.request.urlopen(HEALTH, timeout=timeout) as r:
            return bool(json.load(r).get("ok"))
    except Exception:
        return False


def ensure(quiet: bool = False) -> bool:
    if healthy():
        return True
    with LOG.open("a") as log:
        subprocess.Popen([sys.executable, str(HERE / "server.py")], stdout=log, stderr=log,
                         stdin=subprocess.DEVNULL, start_new_session=True, cwd=HERE.parents[1])
    for _ in range(30):
        time.sleep(0.2)
        if healthy():
            if not quiet:
                print("[digest] server started on 127.0.0.1:8765", file=sys.stderr)
            return True
    print(f"[digest] server did not start; see {LOG}", file=sys.stderr)
    return False


if __name__ == "__main__":
    ok = ensure()
    print("digest server: " + ("up" if ok else "DOWN"))
    sys.exit(0 if ok else 1)
