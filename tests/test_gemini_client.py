"""Tests for the Claude fallback in tools/gemini_client.py (no network: both providers are stubbed)."""
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import gemini_client as gc  # noqa: E402


def cli_result(result: str, is_error=False, code=0):
    env = {"result": result, "is_error": is_error, "total_cost_usd": 0.002,
           "usage": {"input_tokens": 400, "output_tokens": 20}, "modelUsage": {"claude-sonnet-5-5": {}}}
    return subprocess.CompletedProcess([], code, stdout=json.dumps(env), stderr="")


class FallbackTest(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict("os.environ", {"LLM_FALLBACK": "claude"})
        self.env.start()
        self.no_gemini = mock.patch.object(gc, "gemini_json", side_effect=gc.GeminiError(["daily quota used up"]))
        self.no_gemini.start()

    def tearDown(self):
        mock.patch.stopall()

    def test_falls_back_to_claude(self):
        with mock.patch.object(gc.subprocess, "run", return_value=cli_result('```json\n{"ok": true}\n```')):
            out, meta = gc.generate_json("x", task="t", usage_log=None)
        self.assertEqual(out, {"ok": True})
        self.assertEqual(meta["model"], "claude:claude-sonnet-5-5")
        self.assertEqual(meta["cost_usd"], 0.002)

    def test_both_fail_raises_with_both_errors(self):
        with mock.patch.object(gc.subprocess, "run", return_value=cli_result("usage limit reached", is_error=True, code=1)):
            with self.assertRaises(gc.GeminiError) as cm:
                gc.generate_json("x", task="t", usage_log=None)
        self.assertIn("daily quota used up", cm.exception.errors)
        self.assertTrue(any(e.startswith("claude:") for e in cm.exception.errors))

    def test_non_json_answer_is_an_error(self):
        with mock.patch.object(gc.subprocess, "run", return_value=cli_result("Sorry, I can't.")):
            with self.assertRaises(gc.GeminiError):
                gc.generate_json("x", task="t", usage_log=None)

    def test_fallback_off(self):
        with mock.patch.dict("os.environ", {"LLM_FALLBACK": "off"}), mock.patch.object(gc.subprocess, "run") as run:
            with self.assertRaises(gc.GeminiError):
                gc.generate_json("x", task="t", usage_log=None)
            run.assert_not_called()

    def test_pinned_key_probe_skips_claude(self):
        with mock.patch.object(gc.subprocess, "run") as run:
            with self.assertRaises(gc.GeminiError):
                gc.generate_json("x", task="t", key="k", usage_log=None)
            run.assert_not_called()


class BudgetTest(unittest.TestCase):
    """budget caps total Gemini time, so autofill answers inside the extension bridge's 120 s timeout."""

    def setUp(self):
        self.clock = [1000.0]
        self.timeouts = []

        def slow_post(model, body, key, timeout):  # every request hangs for its full timeout
            self.timeouts.append(timeout)
            self.clock[0] += timeout
            raise TimeoutError

        mock.patch.object(gc.time, "time", side_effect=lambda: self.clock[0]).start()
        mock.patch.object(gc.time, "sleep").start()
        mock.patch.object(gc, "_reserve", return_value=("m", "k1", "key")).start()
        mock.patch.object(gc, "api_keys", return_value=[("k1", "key")]).start()
        mock.patch.object(gc, "_post", side_effect=slow_post).start()

    def tearDown(self):
        mock.patch.stopall()

    def test_budget_bounds_total_time(self):
        with self.assertRaises(gc.GeminiError) as cm:
            gc.gemini_json("p", task="t", timeout=60, models=["m"], max_wait=45, usage_log=None, budget=70)
        self.assertEqual(self.timeouts, [60, 10])  # second request gets only what is left
        self.assertLessEqual(self.clock[0] - 1000.0, 70)
        self.assertIn("time budget", str(cm.exception))

    def test_no_budget_keeps_old_behaviour(self):
        with self.assertRaises(gc.GeminiError):
            gc.gemini_json("p", task="t", timeout=60, models=["m"], max_wait=45, usage_log=None)
        self.assertEqual(self.timeouts, [60] * 12)


if __name__ == "__main__":
    unittest.main()


class LocalTierTest(unittest.TestCase):
    """Third tier: local Ollama, only for batch callers that pass local=True."""

    def setUp(self):
        mock.patch.dict("os.environ", {"LLM_FALLBACK": "claude", "LLM_LOCAL": "on"}).start()
        mock.patch.object(gc, "gemini_json", side_effect=gc.GeminiError(["503 busy"])).start()
        mock.patch.object(gc, "claude_json", side_effect=gc.GeminiError(["claude:haiku: OAuth expired"])).start()

    def tearDown(self):
        mock.patch.stopall()

    def test_local_used_when_cloud_fails(self):
        with mock.patch.object(gc, "ollama_json", return_value=([{"i": 0}], {"model": "ollama:q"})) as o:
            out, meta = gc.generate_json("x", task="fit", usage_log=None, local=True)
        o.assert_called_once()
        self.assertEqual(out, [{"i": 0}])

    def test_interactive_callers_never_hit_local(self):
        with mock.patch.object(gc, "ollama_json") as o:
            with self.assertRaises(gc.GeminiError) as cm:
                gc.generate_json("x", task="autofill", usage_log=None)
        o.assert_not_called()
        self.assertIn("claude:haiku: OAuth expired", cm.exception.errors)

    def test_local_off_env(self):
        with mock.patch.dict("os.environ", {"LLM_LOCAL": "off"}), mock.patch.object(gc, "ollama_json") as o:
            with self.assertRaises(gc.GeminiError):
                gc.generate_json("x", task="fit", usage_log=None, local=True)
        o.assert_not_called()

    def test_ollama_reply_parsing(self):
        class R:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return json.dumps({"response": "<think>hm</think>Here:\n[{\"i\": 1}]",
                                               "prompt_eval_count": 5, "eval_count": 3}).encode()
        with mock.patch.object(gc.urllib.request, "urlopen", return_value=R()):
            out, meta = gc.ollama_json("x", task="fit", usage_log=None)
        self.assertEqual(out, [{"i": 1}])
        self.assertEqual(meta["tokens"], 8)
