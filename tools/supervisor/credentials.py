#!/usr/bin/env python3
"""Secure credentials vault for the Supervisor.

Loads portal and ATS login credentials from environment variables and local .env files.
Maps URLs and portal names (Workday, Oracle, iCIMS, SmartRecruiters, Microsoft Careers,
LinkedIn, Naukri, etc.) to the correct username/email and password.

Credentials are kept strictly local. Passwords are never sent to external LLMs
or logged in plaintext.
"""
from __future__ import annotations

import os
import re
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load_env() -> dict[str, str]:
    """Read KEY=value lines into os.environ from .env locations, returning the loaded dict."""
    loaded: dict[str, str] = {}
    candidates = [
        ROOT / ".env",
        ROOT.parent / ".env",
        Path.cwd() / ".env",
        Path.home() / ".env",
    ]
    seen_paths = set()
    for env_path in candidates:
        try:
            resolved = env_path.resolve()
            if resolved in seen_paths or not resolved.exists():
                continue
            seen_paths.add(resolved)
            for line in resolved.read_text().splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if k and k not in os.environ:
                    os.environ[k] = v
                loaded[k] = v
        except (OSError, PermissionError):
            pass

    # Merge current os.environ
    for k, v in os.environ.items():
        loaded[k] = v
    return loaded


# Known portal patterns to specific environment variable prefixes
PORTAL_MAPPINGS = [
    (r"myworkdayjobs\.com|workday\.com", "WORKDAY"),
    (r"oraclecloud\.com|taleo\.net", "ORACLE"),
    (r"icims\.com", "ICIMS"),
    (r"smartrecruiters\.com", "SMARTRECRUITERS"),
    (r"careers\.microsoft\.com|apply\.careers\.microsoft\.com", "MICROSOFT"),
    (r"linkedin\.com", "LINKEDIN"),
    (r"naukri\.com", "NAUKRI"),
    (r"greenhouse\.io", "GREENHOUSE"),
    (r"lever\.co", "LEVER"),
    (r"ashbyhq\.com", "ASHBY"),
    (r"successfactors|jobs2web\.com", "SUCCESSFACTORS"),
    (r"rippling\.com", "RIPPLING"),
    (r"zoho\.com|zohorecruit\.com", "ZOHO"),
]

DEFAULT_EMAIL = "you@example.com"


class CredentialVault:
    """Manages secure access to applicant credentials for portal logins."""

    def __init__(self):
        self.env = load_env()

    def reload(self) -> None:
        self.env = load_env()

    def detect_portal(self, url_or_name: str) -> str:
        """Identify portal identifier name from URL or free text."""
        target = url_or_name.lower().strip()
        for pattern, portal_key in PORTAL_MAPPINGS:
            if re.search(pattern, target, re.I):
                return portal_key
        # Check direct mentions
        for _, portal_key in PORTAL_MAPPINGS:
            if portal_key.lower() in target:
                return portal_key
        return "DEFAULT"

    def get_credentials(self, url_or_portal: str) -> tuple[str, str, str]:
        """Return (username_or_email, password, portal_name) for a given URL or portal name.

        Order of resolution for password:
        1. <PORTAL>_PASSWORD (e.g., WORKDAY_PASSWORD)
        2. <PORTAL>_PASS
        3. PORTAL_DEFAULT_PASSWORD
        4. PORTAL_PASSWORD
        5. APPLICANT_PASSWORD

        Order of resolution for identifier (username/email):
        1. <PORTAL>_EMAIL or <PORTAL>_USERNAME
        2. PORTAL_DEFAULT_EMAIL or PORTAL_DEFAULT_USERNAME
        3. PORTAL_EMAIL or APPLICANT_EMAIL
        4. Fallback to candidate email from candidate profile
        """
        portal = self.detect_portal(url_or_portal)

        # Resolve Password
        password = ""
        if portal != "DEFAULT":
            password = self.env.get(f"{portal}_PASSWORD") or self.env.get(f"{portal}_PASS") or ""
        if not password:
            password = (
                self.env.get("PORTAL_DEFAULT_PASSWORD")
                or self.env.get("PORTAL_PASSWORD")
                or self.env.get("APPLICANT_PASSWORD")
                or ""
            )

        # Resolve Identifier (Email or Username)
        username = ""
        if portal != "DEFAULT":
            username = (
                self.env.get(f"{portal}_EMAIL")
                or self.env.get(f"{portal}_USERNAME")
                or self.env.get(f"{portal}_USER")
                or ""
            )
        if not username:
            username = (
                self.env.get("PORTAL_DEFAULT_EMAIL")
                or self.env.get("PORTAL_EMAIL")
                or self.env.get("APPLICANT_EMAIL")
                or self.env.get("PORTAL_DEFAULT_USERNAME")
                or DEFAULT_EMAIL
            )

        return username, password, portal

    def has_password(self, url_or_portal: str) -> bool:
        _, pw, _ = self.get_credentials(url_or_portal)
        return bool(pw)

    def summary(self) -> dict:
        """Return safe overview of configured credentials without exposing secrets."""
        configured_portals = []
        for _, portal_key in PORTAL_MAPPINGS:
            pw = self.env.get(f"{portal_key}_PASSWORD") or self.env.get(f"{portal_key}_PASS")
            usr = self.env.get(f"{portal_key}_EMAIL") or self.env.get(f"{portal_key}_USERNAME")
            if pw or usr:
                configured_portals.append({
                    "portal": portal_key,
                    "has_password": bool(pw),
                    "user": usr or "(default)",
                })
        has_default_pw = bool(
            self.env.get("PORTAL_DEFAULT_PASSWORD")
            or self.env.get("PORTAL_PASSWORD")
            or self.env.get("APPLICANT_PASSWORD")
        )
        default_email = (
            self.env.get("PORTAL_DEFAULT_EMAIL")
            or self.env.get("PORTAL_EMAIL")
            or self.env.get("APPLICANT_EMAIL")
            or DEFAULT_EMAIL
        )
        return {
            "has_default_password": has_default_pw,
            "default_email": default_email,
            "configured_portals": configured_portals,
        }


vault = CredentialVault()

