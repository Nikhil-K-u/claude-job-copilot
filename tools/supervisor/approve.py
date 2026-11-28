#!/usr/bin/env python3
"""PreToolUse supervisor: auto-approve routine calls, block dangerous ones, log every decision.

Claude Code pipes the hook payload (tool_name, tool_input) on stdin. Three outcomes:
- allow: the call matches a routine rule below, so it runs without a prompt.
- deny:  the call matches a guardrail, so it is blocked with a reason Claude sees.
- none:  anything else goes through the normal permission flow (auto-mode check or the user).

Submits, clicks, typing, logins, OTPs and CAPTCHAs are never auto-approved here.
Decisions append to tools/supervisor/decisions.jsonl (gitignored).
"""
import json
import re
import shlex
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

REPO = Path(__file__).resolve().parents[2]
LOG = Path(__file__).with_name("decisions.jsonl")
VET_CACHE = REPO / "tools/page_digest/vet_cache.json"
SCRATCH = "/private/tmp/claude-501/"
MEMORY = str(Path.home() / ".claude/projects/<project-slug>/memory")
CHROME = "mcp__claude-in-chrome__"

# Files the agent may never edit: its own guardrails and permission settings.
GUARDED = re.compile(r"(\.claude/settings(\.local)?\.json|tools/supervisor/|\.git/)")

# Bash segments that are routine in this repo (each piece of a && / ; / | chain must match).
BASH_OK = re.compile(
    r"^(cd\s|python3?\s+(-I\s+)?tools/|python3?\s+(-I\s+)?-c\s|bun\s+run\s+\.agents/skills/|"
    r"lualatex\s|xelatex\s|pdftotext\s|ls(\s|$)|cat\s|head\s|tail\s|wc\s|grep\s|rg\s|jq\s|sort(\s|$)|"
    r"uniq(\s|$)|cut\s|diff\s|echo\s|printf\s|pwd$|date(\s|$)|which\s|mkdir\s+-p\s|cp\s|mv\s+cv/|"
    r"git\s+(status|diff|log|show|branch)(\s|$))"
)
BASH_DENY = [
    (re.compile(r"\brm\s+-[a-z]*r[a-z]*f?\b(?!.*\b(cv|cover_letters)/build\b)"), "recursive delete outside cv/ or cover_letters/ build dirs"),
    (re.compile(r"\bgit\s+(push|remote\s+(add|set-url)|reset\s+--hard|clean\s+-[a-z]*f)"), "git push/remote/reset/clean is the user's call"),
    (re.compile(r"\bsudo\b"), "sudo"),
    (re.compile(r"\b(curl|wget)\b[^|]*\|\s*(ba|z)?sh\b"), "piping a download into a shell"),
    (re.compile(r"\bsecurity\s+(find|dump|export)-"), "reading the macOS Keychain"),
    (re.compile(r"\bdefaults\s+write\b|\bcsrutil\b|\bspctl\b"), "changing system settings"),
    (re.compile(r"\.claude/settings(\.local)?\.json|tools/supervisor/"), "touching the supervisor or permission settings"),
]

# Browser guardrails: credentials, OTPs, CAPTCHAs, payments, account sign-ups.
JS_DENY = re.compile(
    r"password|passwd|\botp\b|one[-_ ]?time|captcha|recaptcha|hcaptcha|turnstile|"
    r"card[-_ ]?number|\bcvv\b|\bupi\b|create[-_ ]?account|sign[-_ ]?up|register",
    re.I,
)
PAY_URL = re.compile(r"checkout|/payment|/pay/|razorpay|paytm|stripe\.com|paypal\.com", re.I)
# The page_digest helpers read or fill a form step; they never press Next or Submit.
JS_HELPER = re.compile(r"^\s*(for\s*\(.*?\)\s*await[^;]*;\s*)?(return\s+)?(await\s+)?(window\.)?__(digest|autofill|fill)\b", re.S)

CHROME_READ = {"tabs_context_mcp", "tabs_create_mcp", "get_page_text", "read_page", "find",
               "read_console_messages", "read_network_requests", "list_connected_browsers"}
COMPUTER_READ = {"screenshot", "scroll", "wait", "zoom", "hover"}


def vet_verdict(url: str):
    host = (urlparse(url).hostname or "").lower()
    try:
        cache = json.loads(VET_CACHE.read_text())
    except Exception:
        return host, None
    parts = host.split(".")
    for i in range(len(parts) - 1):  # exact host first, then parent domains
        entry = cache.get(".".join(parts[i:]))
        if entry:
            return host, entry.get("verdict")
    return host, None


def in_workspace(path: str) -> bool:
    p = str(Path(path).expanduser().resolve()) if path else ""
    return p.startswith(str(REPO)) or p.startswith(SCRATCH) or p.startswith("/tmp/claude-501/") or p.startswith(MEMORY)


def split_segments(cmd: str):
    """Split a shell line on ; && || | outside quotes, keeping each segment's original text."""
    segments, start, quote, i = [], 0, None, 0
    while i < len(cmd):
        c = cmd[i]
        if quote:
            if c == "\\" and quote == '"':
                i += 1
            elif c == quote:
                quote = None
        elif c in "'\"":
            quote = c
        elif c == "\\":
            i += 1
        elif c in ";|&\n" and not (c == "&" and (cmd[i - 1:i] == ">" or cmd[i + 1:i + 2] == ">")):
            segments.append(cmd[start:i])
            while i + 1 < len(cmd) and cmd[i + 1] in ";|&":
                i += 1
            start = i + 1
        i += 1
    segments.append(cmd[start:])
    return [s.strip() for s in segments if s.strip()]


def bash(cmd: str):
    for rx, why in BASH_DENY:
        if rx.search(cmd):
            return "deny", why
    if re.search(r"\$\(|`|<\(", cmd):
        return None, "command substitution"
    for m in re.finditer(r"(?<![0-9&])>>?\s*([^\s;&|]+)", cmd):
        target = m.group(1).strip("'\"")
        if target != "/dev/null" and target.startswith("/") and not in_workspace(target):
            return None, "redirect outside workspace"
    if re.search(r"python3?\s+(-I\s+)?-c\s", cmd) and re.search(
            r"rmtree|os\.remove|unlink|rmdir|subprocess|os\.system|popen|urlopen|requests\.|http\.client|socket", cmd):
        return None, "inline python with deletes, subprocesses or network"
    for s in split_segments(cmd):
        if re.match(r"(cp|mv|mkdir)\s", s):
            for arg in shlex.split(s, posix=True)[1:]:
                if arg.startswith(("/", "~")) and not in_workspace(arg):
                    return None, f"{s.split()[0]} outside workspace"
        s = re.sub(r"^\s*(\w+=\S+\s+)+", "", s)  # leading VAR=value
        s = re.sub(r"\s*2>(&1|/dev/null)\s*$", "", s)
        if not BASH_OK.match(s):
            return None, f"not routine: {s[:60]}"
    return "allow", "routine repo command"


def decide(tool: str, inp: dict):
    if tool in {"Read", "Grep", "Glob", "ToolSearch", "TodoWrite", "TaskCreate", "TaskUpdate"}:
        return "allow", "read-only"
    if tool in {"Edit", "Write", "NotebookEdit"}:
        path = inp.get("file_path") or inp.get("notebook_path") or ""
        if GUARDED.search(path):
            return "deny", "the supervisor and permission settings are edited by the user only"
        if in_workspace(path):
            return "allow", "edit inside the workspace"
        return None, "edit outside the workspace"
    if tool == "Bash":
        return bash(inp.get("command", ""))
    if tool.startswith("mcp__claude_ai_Gmail__"):
        name = tool.rsplit("__", 1)[1]
        if re.match(r"(send|reply|forward|trash|delete|mark_.*spam|create_label|update_label)", name):
            return "deny", "Gmail is read-only for the agent"
        if re.match(r"(search|get|list)_", name):
            return "allow", "Gmail read"
        return None, "Gmail write"
    if tool == "ArtifactData":
        if inp.get("action") in {"get", "list", "query"}:
            return "allow", "checklist read"
        if inp.get("action") in {"set", "update", "batch"} and inp.get("collection", "jobs") == "jobs":
            return "allow", "checklist write (jobs)"
        return None, "checklist delete"
    if tool.startswith(CHROME):
        name = tool[len(CHROME):]
        if name in CHROME_READ:
            return "allow", "browser read"
        if name == "navigate":
            url = inp.get("url", "")
            if url in {"back", "forward"}:
                return "allow", "history"
            if PAY_URL.search(url):
                return "deny", "payment page"
            host, verdict = vet_verdict(url)
            if verdict == "block":
                return "deny", f"vet_url blocked {host}"
            if verdict is None:
                return "deny", f"run python3 tools/page_digest/vet_url.py on {host} first"
            if verdict == "safe":
                return "allow", f"vetted safe: {host}"
            return None, f"vet_url caution: {host}"
        if name == "javascript_tool":
            code = inp.get("text") or inp.get("code") or ""
            if JS_DENY.search(code):
                return "deny", "JS touches passwords, OTPs, CAPTCHAs, payments or sign-up"
            if JS_HELPER.match(code) and not re.search(r"\.click\(|submit|requestSubmit", code, re.I):
                return "allow", "page_digest helper (reads or fills, never submits)"
            return None, "custom JS"
        if name == "form_input":
            if JS_DENY.search(json.dumps(inp)):
                return "deny", "field looks like a credential, OTP or payment"
            return None, "form input"
        if name == "file_upload":
            paths = inp.get("paths") or [inp.get("path", "")]
            if paths and all(re.search(r"/(cv|cover_letters)/[^/]+\.pdf$", str(p)) for p in paths):
                return "allow", "uploading a CV or cover letter PDF"
            return None, "upload of another file"
        if name == "computer":
            action = inp.get("action", "")
            if action in COMPUTER_READ:
                return "allow", "browser read"
            if action == "type" and JS_DENY.search(inp.get("text", "")):
                return "deny", "typing something that looks like a credential"
            return None, f"computer {action}"
    return None, "no rule"


def main():
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return 0
    tool = payload.get("tool_name", "")
    inp = payload.get("tool_input") or {}
    try:
        decision, reason = decide(tool, inp)
    except Exception as e:  # a supervisor bug must never approve anything
        decision, reason = None, f"supervisor error: {e}"
    summary = inp.get("command") or inp.get("url") or inp.get("file_path") or inp.get("action") or ""
    try:
        with LOG.open("a") as f:
            f.write(json.dumps({"t": time.strftime("%Y-%m-%dT%H:%M:%S"), "tool": tool,
                                "decision": decision or "pass", "reason": reason,
                                "what": str(summary)[:200]}) + "\n")
    except Exception:
        pass
    if decision:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": decision,
            "permissionDecisionReason": f"supervisor: {reason}",
        }}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
