#!/usr/bin/env python3
"""Unit tests for the Supervisor Local Running LLM and Credential Vault."""
from __future__ import annotations

import os
import unittest
import unittest.mock
from unittest.mock import patch

from tools.supervisor.credentials import CredentialVault
from tools.supervisor.local_llm import LocalRuleClassifier, LocalLLMSupervisor


class TestSupervisorCredentials(unittest.TestCase):
    def setUp(self):
        self.mock_env = {
            "PORTAL_DEFAULT_EMAIL": "test_applicant@example.com",
            "PORTAL_DEFAULT_PASSWORD": "DefaultSecret123!",
            "WORKDAY_EMAIL": "workday_user@example.com",
            "WORKDAY_PASSWORD": "WorkdaySecret456!",
            "MICROSOFT_PASSWORD": "MicrosoftSecret789!",
        }

    def test_portal_detection(self):
        vault = CredentialVault()
        self.assertEqual(vault.detect_portal("https://nike.myworkdayjobs.com/careers"), "WORKDAY")
        self.assertEqual(vault.detect_portal("https://apply.careers.microsoft.com/job/1"), "MICROSOFT")
        self.assertEqual(vault.detect_portal("https://careers-example.icims.com/jobs"), "ICIMS")
        self.assertEqual(vault.detect_portal("https://jobs.smartrecruiters.com/Test/1"), "SMARTRECRUITERS")
        self.assertEqual(vault.detect_portal("https://www.linkedin.com/jobs/view/123"), "LINKEDIN")
        self.assertEqual(vault.detect_portal("https://unknown-ats.com/apply"), "DEFAULT")

    def test_credential_resolution(self):
        with patch.dict(os.environ, self.mock_env, clear=True):
            vault = CredentialVault()
            vault.reload()

            # Workday: has specific email and password
            usr, pw, portal = vault.get_credentials("https://myworkdayjobs.com/job")
            self.assertEqual(usr, "workday_user@example.com")
            self.assertEqual(pw, "WorkdaySecret456!")
            self.assertEqual(portal, "WORKDAY")

            # Microsoft: has specific password, falls back to default email
            usr, pw, portal = vault.get_credentials("https://apply.careers.microsoft.com")
            self.assertEqual(usr, "test_applicant@example.com")
            self.assertEqual(pw, "MicrosoftSecret789!")
            self.assertEqual(portal, "MICROSOFT")

            # Generic: falls back to default email and default password
            usr, pw, portal = vault.get_credentials("https://random-ats.com/login")
            self.assertEqual(usr, "test_applicant@example.com")
            self.assertEqual(pw, "DefaultSecret123!")
            self.assertEqual(portal, "DEFAULT")

    def test_summary_does_not_leak_passwords(self):
        with patch.dict(os.environ, self.mock_env, clear=True):
            vault = CredentialVault()
            summary = vault.summary()
            self.assertTrue(summary["has_default_password"])
            self.assertEqual(summary["default_email"], "test_applicant@example.com")
            # Verify no secret password strings are in the summary dictionary representation
            serialized = str(summary)
            self.assertNotIn("DefaultSecret123!", serialized)
            self.assertNotIn("WorkdaySecret456!", serialized)


class TestSupervisorClassifier(unittest.TestCase):
    def test_classify_standard_login_page(self):
        fields = [
            {"cid": "c1", "kind": "email", "label": "Email Address", "name": "user_id"},
            {"cid": "c2", "kind": "password", "label": "Account Password", "name": "passwd"},
        ]
        elements = [
            {"cid": "c3", "tag": "button", "type": "submit", "label": "Sign In"},
            {"cid": "c4", "tag": "a", "label": "Forgot Password?"},
        ]
        res = LocalRuleClassifier.classify_page(
            url="https://company.myworkdayjobs.com/en-US/apply/login",
            title="Sign In - Workday Careers",
            text="Sign in to your candidate account to continue your application.",
            fields=fields,
            elements=elements,
        )
        self.assertTrue(res["is_login"])
        self.assertTrue(res["has_password"])
        self.assertEqual(res["user_cid"], "c1")
        self.assertEqual(res["pass_cid"], "c2")
        self.assertEqual(res["submit_cid"], "c3")

    def test_reject_job_application_form_as_non_login(self):
        # A normal application form has resume, name, phone, but no password field
        fields = [
            {"cid": "10", "kind": "text", "label": "Full Name", "name": "name"},
            {"cid": "11", "kind": "email", "label": "Email", "name": "email"},
            {"cid": "12", "kind": "file", "label": "Resume", "name": "resume"},
        ]
        elements = [
            {"cid": "13", "tag": "button", "type": "submit", "label": "Submit Application"},
        ]
        res = LocalRuleClassifier.classify_page(
            url="https://jobs.lever.co/company/role",
            title="Apply for Software Engineer",
            text="Submit your application below.",
            fields=fields,
            elements=elements,
        )
        self.assertFalse(res["has_password"])
        self.assertIsNone(res["pass_cid"])

    def test_terminal_credential_pause_detection(self):
        sample_cli_output = """
        [2026-10-18 16:30:00] Navigating to https://apply.careers.microsoft.com/jobs/1234567890123456
        Step 1: Parse requirements - DONE
        Step 2: Sign-in required
        apply.careers.microsoft.com job 1234567890123456 - paused at sign-in (the user to sign in); waiting for input
        """
        pause = LocalRuleClassifier.classify_terminal_pause(sample_cli_output)
        self.assertTrue(pause["is_credential_wait"])
        self.assertEqual(pause["portal"], "MICROSOFT")

        no_pause_output = """
        Step 3: Verification passed.
        Compiled main_company_role.tex successfully.
        PDF generated (1 page).
        """
        no_pause = LocalRuleClassifier.classify_terminal_pause(no_pause_output)
        self.assertFalse(no_pause["is_credential_wait"])


class TestSupervisorServerEndpoints(unittest.TestCase):
    def test_supervisor_login_endpoint(self):
        import io
        import json
        from tools.page_digest.server import Handler

        class FakeServer:
            models = None
            key = None
            no_llm = True
            use_llm = False

        class FakeHandler(Handler):
            def __init__(self, path, body):
                self.path = path
                self.requestline = f"POST {path} HTTP/1.1"
                self.request_version = "HTTP/1.1"
                self.client_address = ("127.0.0.1", 8888)
                self.headers = {"Content-Length": str(len(body))}
                self.rfile = io.BytesIO(body.encode())
                self.wfile = io.BytesIO()
                self.server = FakeServer()

        with patch.dict(os.environ, {"WORKDAY_PASSWORD": "TestWorkdayPass123"}, clear=True):
            payload = json.dumps({
                "url": "https://nike.myworkdayjobs.com/login",
                "title": "Sign In - Workday",
                "fields": [
                    {"cid": "u1", "kind": "email", "label": "User ID"},
                    {"cid": "p1", "kind": "password", "label": "Password"},
                ],
                "elements": [
                    {"cid": "s1", "tag": "button", "label": "Sign In"},
                ],
            })
            h = FakeHandler("/supervisor/login", payload)
            h.do_POST()
            res = json.loads(h.wfile.getvalue().split(b"\r\n\r\n", 1)[1])
            self.assertEqual(res["status"], "ok")
            self.assertEqual(res["portal"], "WORKDAY")
            self.assertEqual(res["submit_cid"], "s1")
            self.assertEqual(len(res["plan"]), 2)
            # Find password in plan
            pass_plan = next(p for p in res["plan"] if p["cid"] == "p1")
            self.assertEqual(pass_plan["v"], "TestWorkdayPass123")


class CredentialOriginTests(unittest.TestCase):
    """Passwords go only to a known portal host, and only when that same page asked."""

    URL = "https://nike.myworkdayjobs.com/login"

    def _login(self, headers, url=URL, body_extra=None):
        import io
        import json
        from tools.page_digest.server import Handler

        class FakeServer:
            models = None
            server_address = ("127.0.0.1", 8765)

        payload = json.dumps({"url": url, "title": "Sign In", **(body_extra or {}),
                              "fields": [{"cid": "u1", "kind": "email", "label": "User ID"},
                                         {"cid": "p1", "kind": "password", "label": "Password"}],
                              "elements": [{"cid": "s1", "tag": "button", "label": "Sign In"}]})
        h = Handler.__new__(Handler)
        h.path, h.requestline, h.request_version = "/supervisor/login", "POST /supervisor/login HTTP/1.1", "HTTP/1.1"
        h.client_address = ("127.0.0.1", 8888)
        h.headers = {"Content-Length": str(len(payload)), **headers}
        h.rfile, h.wfile, h.server = io.BytesIO(payload.encode()), io.BytesIO(), FakeServer()
        with patch.dict(os.environ, {"WORKDAY_PASSWORD": "TestWorkdayPass123"}, clear=True):
            h.do_POST()
        return json.loads(h.wfile.getvalue().split(b"\r\n\r\n", 1)[1])

    def test_same_portal_page_gets_password(self):
        res = self._login({"Origin": "https://nike.myworkdayjobs.com"})
        self.assertEqual(res["status"], "ok")

    def test_other_site_is_refused(self):
        res = self._login({"Origin": "https://evil.example"})
        self.assertEqual(res["status"], "refused")
        self.assertNotIn("TestWorkdayPass123", json_dump(res))

    def test_unknown_host_is_refused_even_when_it_asks_itself(self):
        res = self._login({"Origin": "https://jobs.example.com"}, url="https://jobs.example.com/login")
        self.assertEqual(res["status"], "refused")

    def test_lookalike_host_is_refused(self):
        url = "https://myworkdayjobs.com.evil.example/login"
        res = self._login({"Origin": "https://myworkdayjobs.com.evil.example"}, url=url)
        self.assertEqual(res["status"], "refused")

    def test_extension_uses_tab_origin(self):
        ok = self._login({"Origin": "chrome-extension://abc", "X-PD-Page-Origin": "https://nike.myworkdayjobs.com"})
        bad = self._login({"Origin": "chrome-extension://abc", "X-PD-Page-Origin": "https://evil.example"})
        self.assertEqual((ok["status"], bad["status"]), ("ok", "refused"))

    def test_page_cannot_fake_relay_origin(self):
        res = self._login({"Origin": "https://evil.example"}, body_extra={"_page_origin": "https://nike.myworkdayjobs.com"})
        self.assertEqual(res["status"], "refused")

    def test_autofill_leaves_password_without_creds(self):
        from tools.page_digest.server import autofill_plan
        payload = {"url": self.URL, "fields": [{"cid": "p1", "kind": "password", "label": "Password"}]}
        with patch.dict(os.environ, {"WORKDAY_PASSWORD": "TestWorkdayPass123"}, clear=True):
            res = autofill_plan(payload, creds=False)
        self.assertFalse(any(p["cid"] == "p1" for p in res["plan"]))
        self.assertTrue(any(x["cid"] == "p1" for x in res["left"]))


class TestLocalLLMClient(unittest.TestCase):
    """Fallback-model choice and JSON parsing (Ollama 0.40 + qwen3.5 has no structured output)."""

    def _health(self, models):
        sup = LocalLLMSupervisor()
        resp = unittest.mock.MagicMock()
        resp.__enter__.return_value = resp
        with patch("urllib.request.urlopen", return_value=resp), \
                patch("json.load", return_value={"models": [{"name": m} for m in models]}):
            return sup.check_health()

    def test_uses_fallback_model_when_main_missing(self):
        h = self._health(["llama3.2:3b"])
        self.assertTrue(h["model_present"])
        self.assertEqual(h["selected_model"], "llama3.2:3b")

    def test_prefers_main_model(self):
        self.assertEqual(self._health(["llama3.2:3b", "qwen3.5:9b"])["selected_model"], "qwen3.5:9b")

    def test_no_known_model(self):
        self.assertFalse(self._health(["mistral:7b"])["model_present"])

    def test_parse_json_reply_tolerates_fences(self):
        from tools.supervisor.local_llm import _parse_json_reply
        self.assertEqual(_parse_json_reply('```json\n{"is_login": true}\n```'), {"is_login": True})
        self.assertIsNone(_parse_json_reply("no json here"))


def json_dump(obj):
    import json
    return json.dumps(obj)


if __name__ == "__main__":
    unittest.main()

