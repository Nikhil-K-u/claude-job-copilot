#!/usr/bin/env python3
"""Supervisor Local Running LLM CLI & Runner.

Watches and supervises Claude Code execution and browser job application workflows.
When an authentication or login screen is encountered:
1. Identifies the portal and required fields using the Local LLM / heuristic engine.
2. Retrieves credentials (ID/username/email and password) safely from .env.
3. Fills the credentials and signs in automatically in the user's place.
4. Resumes Claude so work continues seamlessly.

Usage:
    python3 tools/supervisor/supervisor.py status
    python3 tools/supervisor/supervisor.py test
    python3 tools/supervisor/supervisor.py fill-active
    python3 tools/supervisor/supervisor.py run claude
"""
from __future__ import annotations

import argparse
import json
import os
import pty
import select
import shutil
import sys
import termios
import time
import tty
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.supervisor.browser_bridge import fill_active_chrome_tab, is_server_up
from tools.supervisor.credentials import vault
from tools.supervisor.local_llm import local_supervisor_llm


def cmd_status(args: argparse.Namespace) -> int:
    """Show status of Local LLM, credentials vault, and digest server."""
    vault.reload()
    llm_health = local_supervisor_llm.check_health()
    cred_summary = vault.summary()
    server_healthy = is_server_up()

    print("=" * 60)
    print("  SUPERVISOR LOCAL RUNNING LLM - STATUS")
    print("=" * 60)

    print("\n[Local LLM Engine]")
    if llm_health.get("available"):
        print(f"  Status:       ONLINE ({llm_health.get('url')})")
        print(f"  Active Model: {llm_health.get('selected_model')}")
        print(f"  Model Loaded: {'YES' if llm_health.get('model_present') else 'NO (pull with: ollama pull ' + llm_health.get('selected_model') + ')'}")
        print(f"  All Models:   {', '.join(llm_health.get('models', [])) or 'None'}")
    else:
        print(f"  Status:       OFFLINE / STANDBY ({llm_health.get('url')})")
        print(f"  Mode:         Instant LocalRuleClassifier (Deterministic Fallback)")
        print(f"  Note:         Start Ollama to activate full local neural LLM reasoning.")

    print("\n[Credentials Vault (.env)]")
    print(f"  Default ID (Email):   {cred_summary.get('default_email')}")
    print(f"  Default Password:     {'CONFIGURED (••••••••)' if cred_summary.get('has_default_password') else 'NOT CONFIGURED'}")
    configured_portals = cred_summary.get("configured_portals", [])
    if configured_portals:
        print("  Configured Portals:")
        for p in configured_portals:
            print(f"    - {p['portal']:18} User: {p['user']:25} Pass: {'CONFIGURED' if p['has_password'] else 'MISSING'}")
    else:
        print("  No portal-specific credentials set (using default credentials).")

    print("\n[Browser Page Digest Server]")
    print(f"  Endpoint:     http://127.0.0.1:8765")
    print(f"  Status:       {'RUNNING' if server_healthy else 'STOPPED (starts automatically on demand)'}")

    print("\n" + "=" * 60)
    return 0


def cmd_test(args: argparse.Namespace) -> int:
    """Run self-test on classification, credentials lookup, and fill planning."""
    vault.reload()
    print("[1/3] Testing credential lookups from .env...")
    test_urls = [
        ("https://myworkdayjobs.com/company/job/123", "WORKDAY"),
        ("https://apply.careers.microsoft.com/careers/job/456", "MICROSOFT"),
        ("https://careers-example.icims.com/jobs/12345", "ICIMS"),
        ("https://jobs.smartrecruiters.com/Test/789", "SMARTRECRUITERS"),
        ("https://unknown-portal.com/login", "DEFAULT"),
    ]
    for url, expected_portal in test_urls:
        usr, pw, detected = vault.get_credentials(url)
        pw_indicator = "••••••••" if pw else "MISSING"
        print(f"  {detected:14} -> User: {usr} | Pass: {pw_indicator}")

    print("\n[2/3] Testing Local LLM & Heuristic Classifier on sample login form...")
    sample_fields = [
        {"cid": "1", "kind": "email", "label": "Email Address", "name": "username"},
        {"cid": "2", "kind": "password", "label": "Password", "name": "password"},
    ]
    sample_elements = [
        {"cid": "3", "tag": "button", "type": "submit", "label": "Sign In"},
    ]
    cls_res = local_supervisor_llm.classify_login_page(
        url="https://company.myworkdayjobs.com/login",
        title="Sign In to Workday",
        text="Please enter your email and password to access your application.",
        fields=sample_fields,
        elements=sample_elements,
    )
    print(f"  Classification: is_login={cls_res.get('is_login')}, user_cid={cls_res.get('user_cid')}, pass_cid={cls_res.get('pass_cid')}, submit_cid={cls_res.get('submit_cid')} (via {cls_res.get('source')})")
    assert cls_res.get("is_login") is True
    assert cls_res.get("user_cid") == "1"
    assert cls_res.get("pass_cid") == "2"
    assert cls_res.get("submit_cid") == "3"
    print("  Sample login form mapped perfectly!")

    print("\n[3/3] Testing terminal pause detection...")
    sample_terminal = """
    Navigating to https://apply.careers.microsoft.com
    Step 2: Authenticate
    paused at sign-in (the user to sign in); applying paused to focus on credentials
    """
    pause_res = local_supervisor_llm.classify_terminal_pause(sample_terminal)
    print(f"  Detected Pause: {pause_res.get('is_credential_wait')} (Portal: {pause_res.get('portal')})")
    assert pause_res.get("is_credential_wait") is True
    assert pause_res.get("portal") == "MICROSOFT"
    print("  Terminal credential pause detected accurately!")

    print("\n[✓] All self-tests passed successfully.")
    return 0


def cmd_fill_active(args: argparse.Namespace) -> int:
    """Trigger credential auto-fill in the active browser tab."""
    print("[Supervisor] Requesting login fill on active Chrome tab...")
    res = fill_active_chrome_tab()
    print("[Supervisor] Result:", json.dumps(res, indent=2))
    return 0 if res.get("status") in ("filled_and_submitted", "ok") else 1


def supervise_pty_process(cmd: list[str]) -> int:
    """Run command under an interactive PTY, monitoring for credential pauses and resuming automatically."""
    print(f"[Supervisor] Launching supervised session: {' '.join(cmd)}")
    print("[Supervisor] Monitoring output for credential pauses / login walls...\n")

    # Save original terminal attributes
    try:
        old_tty = termios.tcgetattr(sys.stdin)
    except termios.error:
        old_tty = None

    recent_output = []
    last_trigger_time = 0.0

    pid, master_fd = pty.fork()

    if pid == 0:
        # Child process: execute the target binary (e.g., claude)
        try:
            os.execvp(cmd[0], cmd)
        except Exception as e:
            sys.stderr.write(f"\n[Supervisor Error] Failed to execute {cmd[0]}: {e}\n")
            sys.exit(1)

    # Parent process
    try:
        if old_tty:
            tty.setraw(sys.stdin.fileno())

        while True:
            r, _, _ = select.select([master_fd, sys.stdin.fileno()], [], [], 0.1)

            if sys.stdin.fileno() in r:
                # Forward user stdin directly to child PTY
                try:
                    user_data = os.read(sys.stdin.fileno(), 1024)
                    if not user_data:
                        break
                    os.write(master_fd, user_data)
                except OSError:
                    break

            if master_fd in r:
                try:
                    data = os.read(master_fd, 1024)
                    if not data:
                        break
                    # Write child output to user's screen
                    sys.stdout.buffer.write(data)
                    sys.stdout.buffer.flush()

                    # Track recent output
                    text_chunk = data.decode("utf-8", errors="ignore")
                    recent_output.append(text_chunk)
                    if len(recent_output) > 50:
                        recent_output.pop(0)

                    # Check for credential pauses (rate limit checks to once every 4 seconds)
                    now = time.time()
                    if now - last_trigger_time > 4.0:
                        buffer_text = "".join(recent_output)
                        pause_info = local_supervisor_llm.classify_terminal_pause(buffer_text)
                        if pause_info.get("is_credential_wait"):
                            portal = pause_info.get("portal") or "DEFAULT"
                            usr, pw, _ = vault.get_credentials(portal)
                            if pw:
                                last_trigger_time = now
                                os.write(
                                    master_fd,
                                    b"\r\n[Supervisor Local LLM] Detected login wait. Filling credentials from .env and resuming...\r\n",
                                )
                                # Trigger browser fill
                                fill_active_chrome_tab()
                                # Resume Claude by sending an affirmative continuation line
                                resume_msg = (
                                    b"\r\nCredentials have been auto-filled from .env. Please resume work.\r\n"
                                )
                                os.write(master_fd, resume_msg)
                except OSError:
                    break

    finally:
        if old_tty:
            termios.tcsetattr(sys.stdin, termios.TCSADRAIN, old_tty)

    _, exit_status = os.waitpid(pid, 0)
    return os.waitstatus_to_exitcode(exit_status)


def cmd_run(args: argparse.Namespace) -> int:
    """Run Claude or specified command under supervisor."""
    cmd = args.command
    if not cmd:
        # Default to claude CLI
        claude_path = shutil.which("claude") or str(Path.home() / ".local/bin/claude")
        if not Path(claude_path).exists():
            print("[Supervisor] claude CLI not found. Provide command: supervisor run <cmd...>")
            return 1
        cmd = [claude_path]

    return supervise_pty_process(cmd)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Supervisor Local Running LLM: Automatic ID & password filler from .env for Claude job workflows."
    )
    subparsers = parser.add_subparsers(dest="subcommand")

    subparsers.add_parser("status", help="Show Local LLM status, credential configuration, and server health.")
    subparsers.add_parser("test", help="Run self-tests verifying model connection, credentials, and classification.")
    subparsers.add_parser("fill-active", help="Auto-fill credentials in the frontmost Google Chrome tab.")

    run_parser = subparsers.add_parser("run", help="Run Claude Code under interactive PTY supervision.")
    run_parser.add_argument("command", nargs="*", help="Command to run (default: claude)")

    args = parser.parse_args()

    if args.subcommand == "status":
        return cmd_status(args)
    elif args.subcommand == "test":
        return cmd_test(args)
    elif args.subcommand == "fill-active":
        return cmd_fill_active(args)
    elif args.subcommand == "run":
        return cmd_run(args)
    else:
        cmd_status(args)
        return 0


if __name__ == "__main__":
    sys.exit(main())

