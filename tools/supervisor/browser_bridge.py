#!/usr/bin/env python3
"""Browser bridge for the Supervisor.

Provides mechanisms to interact with the local digest server and active Chrome tabs
to trigger credential auto-filling and form submissions.
"""
from __future__ import annotations

import json
import subprocess
import urllib.error
import urllib.request
from typing import Any

DIGEST_SERVER = "http://127.0.0.1:8765"


def is_server_up() -> bool:
    try:
        req = urllib.request.Request(f"{DIGEST_SERVER}/health")
        with urllib.request.urlopen(req, timeout=1.0) as r:
            return bool(json.load(r).get("ok"))
    except Exception:
        return False


def request_supervisor_login(payload: dict[str, Any]) -> dict[str, Any]:
    """Request server-side credential resolution for a login page."""
    try:
        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            f"{DIGEST_SERVER}/supervisor/login",
            data=body,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=45.0) as r:  # local LLM may take up to 30s cold
            return json.load(r)
    except Exception as e:
        return {"error": f"Failed to contact supervisor endpoint: {e}"}


def execute_js_in_active_tab(js_code: str) -> tuple[bool, str]:
    """Execute javascript in the active Google Chrome tab via macOS AppleScript."""
    escaped = js_code.replace('"', '\\"')
    script = f'''
    tell application "Google Chrome"
        if (count of windows) > 0 then
            tell active tab of front window
                return execute javascript "{escaped}"
            end tell
        else
            return "no_windows"
        end if
    end tell
    '''
    try:
        p = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True,
            text=True,
            timeout=5.0,
        )
        if p.returncode == 0:
            return True, p.stdout.strip()
        return False, p.stderr.strip()
    except Exception as e:
        return False, str(e)


def fill_active_chrome_tab() -> dict[str, Any]:
    """Trigger __supervisorLogin() in the frontmost Google Chrome tab."""
    js = """
    (async () => {
        if (typeof window.__supervisorLogin === 'function') {
            return await window.__supervisorLogin();
        }
        return JSON.stringify({error: '__supervisorLogin not installed; ensure page digest extension is active and pd-install dispatched.'});
    })()
    """
    ok, out = execute_js_in_active_tab(js)
    if not ok:
        return {"status": "error", "message": out}
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        return {"status": "raw", "output": out}

