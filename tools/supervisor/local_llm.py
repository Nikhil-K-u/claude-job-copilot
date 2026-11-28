#!/usr/bin/env python3
"""Local Running LLM client for the Supervisor.

Provides fast, local reasoning to detect login walls, map authentication form fields
(username/email, password, submit button), and recognize when Claude is paused
waiting for credentials.

Uses local Ollama / OpenAI-compatible endpoint (Qwen3.5, Llama, Mistral) when available,
and includes an instant deterministic heuristic classifier fallback so the supervisor
is 100% dependable even if Ollama is offline or warming up.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Any

DEFAULT_OLLAMA_URL = "http://localhost:11434"
DEFAULT_MODEL = "qwen3.5:9b"
FALLBACK_MODEL = "llama3.2:3b"


class LocalRuleClassifier:
    """Instant deterministic classifier for login pages and authentication fields."""

    LOGIN_URL_RX = re.compile(
        r"(login|signin|sign-in|auth|account|sso|session|identifier|security|myworkdayjobs|icims|smartrecruiters)",
        re.I,
    )
    LOGIN_TITLE_RX = re.compile(
        r"(sign in|log in|login|signin|authenticate|welcome back|enter password|access account)",
        re.I,
    )
    USERNAME_RX = re.compile(
        r"(user|email|e-mail|login|id|username|identifier|account|candidate)",
        re.I,
    )
    PASSWORD_RX = re.compile(
        r"(password|pass|passwd|pwd|current-password)",
        re.I,
    )
    SUBMIT_RX = re.compile(
        r"^(sign in|log in|login|continue|next|submit|enter|proceed)$",
        re.I,
    )
    PAUSE_RX = re.compile(
        r"(sign[- ]?in|log[- ]?in|login|enter password|paused at sign-in|NEEDS_INPUT.*(?:password|sign-in|login|credentials)|requires? (?:your )?(?:account|login|credentials))",
        re.I,
    )

    @classmethod
    def classify_page(
        cls,
        url: str,
        title: str,
        text: str,
        fields: list[dict],
        elements: list[dict],
    ) -> dict[str, Any]:
        """Classify page and identify login fields deterministically."""
        has_password_field = False
        user_cid = None
        pass_cid = None
        submit_cid = None

        # Inspect fields
        for f in fields:
            cid = f.get("cid")
            kind = (f.get("kind") or f.get("type") or "").lower()
            label = (f.get("label") or "").lower()
            name = (f.get("name") or "").lower()
            fid = (f.get("fid") or "").lower()
            ac = (f.get("ac") or "").lower()
            hay = f"{label} {name} {fid} {ac}"

            if kind == "password" or cls.PASSWORD_RX.search(hay):
                has_password_field = True
                if not pass_cid:
                    pass_cid = cid
            elif (kind in ("text", "email") or not kind) and not user_cid:
                if cls.USERNAME_RX.search(hay):
                    user_cid = cid

        # If user_cid not found yet, pick the first text/email field before password
        if has_password_field and not user_cid:
            for f in fields:
                cid = f.get("cid")
                kind = (f.get("kind") or f.get("type") or "").lower()
                if cid != pass_cid and kind in ("text", "email", ""):
                    user_cid = cid
                    break

        # Find submit/sign-in button from elements
        best_submit_score = 0
        for el in elements:
            cid = el.get("cid")
            tag = (el.get("tag") or "").lower()
            el_type = (el.get("type") or "").lower()
            lbl = (el.get("label") or "").strip()

            if tag in ("button", "a") or el_type in ("button", "submit"):
                if cls.SUBMIT_RX.match(lbl):
                    submit_cid = cid
                    best_submit_score = 10
                    break
                elif cls.LOGIN_TITLE_RX.search(lbl) and best_submit_score < 5:
                    submit_cid = cid
                    best_submit_score = 5

        is_login = bool(
            has_password_field
            or (cls.LOGIN_URL_RX.search(url) and (user_cid or pass_cid))
            or cls.LOGIN_TITLE_RX.search(title)
        )

        return {
            "is_login": is_login,
            "has_password": has_password_field,
            "user_cid": user_cid,
            "pass_cid": pass_cid,
            "submit_cid": submit_cid,
            "confidence": 0.95 if has_password_field else 0.70,
            "source": "heuristic",
        }

    @classmethod
    def classify_terminal_pause(cls, terminal_text: str) -> dict[str, Any]:
        """Detect if Claude Code is paused waiting for user credentials/login."""
        cleaned = terminal_text.strip()
        last_lines = "\n".join(cleaned.splitlines()[-25:])

        m = cls.PAUSE_RX.search(last_lines)
        if not m:
            return {
                "is_credential_wait": False,
                "portal": None,
                "reason": "no credential prompt detected",
            }

        # Identify portal name if mentioned
        portal_hits = re.findall(
            r"(workday|oracle|icims|smartrecruiters|microsoft|linkedin|naukri|greenhouse|lever|ashby)",
            last_lines,
            re.I,
        )
        portal = portal_hits[-1].upper() if portal_hits else "DEFAULT"

        return {
            "is_credential_wait": True,
            "portal": portal,
            "matched_text": m.group(0),
            "reason": "Claude paused waiting for login or authentication",
            "source": "heuristic",
        }


def _parse_json_reply(text: str) -> dict[str, Any] | None:
    """Parse a model reply as a JSON object, tolerating code fences or text around it."""
    try:
        return json.loads(text)
    except ValueError:
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end > start:
            try:
                return json.loads(text[start : end + 1])
            except ValueError:
                return None
    return None


class LocalLLMSupervisor:
    """Supervisory LLM client connecting to local Ollama with heuristic fallback."""

    def __init__(self):
        self.base_url = os.environ.get("LOCAL_LLM_URL", DEFAULT_OLLAMA_URL).rstrip("/")
        self.model = os.environ.get("LOCAL_LLM_MODEL", DEFAULT_MODEL)
        self.fallback_model = os.environ.get("LOCAL_LLM_FALLBACK_MODEL", FALLBACK_MODEL)
        # 30s: a cold load of the 9B model alone takes ~10s on a 16 GB Mac (2026-10-19)
        self.timeout = float(os.environ.get("LOCAL_LLM_TIMEOUT", "30"))

    def check_health(self) -> dict[str, Any]:
        """Check if local LLM server is up and list available models."""
        try:
            req = urllib.request.Request(f"{self.base_url}/api/tags", headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=1.5) as r:
                data = json.load(r)
                models = [m.get("name") for m in data.get("models", [])]
                # Fall back to the smaller model when the main one isn't pulled
                selected = next(
                    (c for c in (self.model, self.fallback_model) if any(c in m for m in models)),
                    None,
                )
                return {
                    "available": True,
                    "url": self.base_url,
                    "models": models,
                    "selected_model": selected or self.model,
                    "model_present": selected is not None,
                }
        except Exception as e:
            return {
                "available": False,
                "url": self.base_url,
                "error": str(e),
                "fallback": "LocalRuleClassifier active",
            }

    def _query_ollama(self, prompt: str, system: str = "", model: str | None = None) -> dict[str, Any] | None:
        """Execute JSON generation against local Ollama instance."""
        payload = {
            "model": model or self.model,
            "prompt": prompt,
            "system": system,
            "format": "json",
            "stream": False,
            "think": False,  # qwen3.5 reasons by default; a field map needs no reasoning
            "options": {"temperature": 0.0},
        }
        # qwen3.5 on Ollama 0.40 rejects format=json ("structured output is unavailable"),
        # so retry once without it and pull the JSON object out of the plain reply.
        for attempt in (payload, {k: v for k, v in payload.items() if k != "format"}):
            try:
                body = json.dumps(attempt).encode("utf-8")
                req = urllib.request.Request(
                    f"{self.base_url}/api/generate",
                    data=body,
                    headers={"Content-Type": "application/json"},
                )
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    resp = json.load(r)
                    return _parse_json_reply(resp.get("response", "{}"))
            except urllib.error.HTTPError:
                continue
            except Exception:
                return None
        return None

    def classify_login_page(
        self,
        url: str,
        title: str,
        text: str,
        fields: list[dict],
        elements: list[dict],
    ) -> dict[str, Any]:
        """Classify page and map login elements using local LLM, falling back to heuristics."""
        # Check rule classifier first for immediate confidence
        rule_res = LocalRuleClassifier.classify_page(url, title, text, fields, elements)
        if rule_res["has_password"] and rule_res["user_cid"] and rule_res["submit_cid"]:
            return rule_res

        # If ambiguous or missing submit, consult local LLM if online
        health = self.check_health()
        if health.get("available") and health.get("model_present"):
            prompt = f"""You are a browser supervisor analyzing a web page for authentication.
URL: {url}
Title: {title}
Page Text: {text[:800]}

Fields:
{json.dumps([{'cid': f.get('cid'), 'kind': f.get('kind') or f.get('type'), 'label': f.get('label'), 'name': f.get('name')} for f in fields[:30]], indent=1)}

Action Elements:
{json.dumps([{'cid': e.get('cid'), 'tag': e.get('tag'), 'label': e.get('label')} for e in elements[:30]], indent=1)}

Identify:
1. Is this a login/sign-in page? (is_login: true/false)
2. Username or Email field cid (user_cid: string or null)
3. Password field cid (pass_cid: string or null)
4. Submit/Sign In button cid (submit_cid: string or null)
5. Name of the portal or service (portal: string)

Reply with ONLY valid JSON:
{{"is_login": true, "user_cid": "...", "pass_cid": "...", "submit_cid": "...", "portal": "..."}}"""

            model = health["selected_model"]
            llm_res = self._query_ollama(prompt, system="Output only JSON.", model=model)
            if isinstance(llm_res, dict) and "is_login" in llm_res:
                return {
                    "is_login": bool(llm_res.get("is_login")),
                    "has_password": bool(llm_res.get("pass_cid")),
                    "user_cid": llm_res.get("user_cid") or rule_res.get("user_cid"),
                    "pass_cid": llm_res.get("pass_cid") or rule_res.get("pass_cid"),
                    "submit_cid": llm_res.get("submit_cid") or rule_res.get("submit_cid"),
                    "portal": llm_res.get("portal") or "UNKNOWN",
                    "confidence": 0.98,
                    "source": f"local_llm:{model}",
                }

        return rule_res

    def classify_terminal_pause(self, terminal_text: str) -> dict[str, Any]:
        """Analyze terminal text to determine if Claude is stopped waiting for login."""
        return LocalRuleClassifier.classify_terminal_pause(terminal_text)


local_supervisor_llm = LocalLLMSupervisor()

