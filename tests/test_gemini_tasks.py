"""Hard rules that tools/gemini_tasks.py re-applies after the model answers (no network)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from gemini_tasks import gate  # noqa: E402


def job(title="Software Engineer", **kw):
    return {"title": title, "experience": {}, "flags": [], **kw}


def test_three_or_more_years_is_low_even_if_model_says_high():
    assert gate(job(experience={"min": 3}), {"fit": "high"})[0] == "low"
    assert gate(job(), {"fit": "high", "years_asked": 5})[0] == "low"


def test_two_years_caps_at_medium():
    assert gate(job(experience={"min": 2}), {"fit": "high", "reason": "x"})[0] == "medium"


def test_level_two_titles_are_low_but_big4_associate_2_is_not():
    assert gate(job("Software Engineer II"), {"fit": "high"})[0] == "low"
    assert gate(job("SDE-2 Backend"), {"fit": "high"})[0] == "low"
    assert gate(job("SIEM Google Secops-Associate 2", experience={"min": 1}), {"fit": "high", "reason": "ok"})[0] == "high"


def test_trust_flags_web_dev_and_closed_are_low():
    assert gate(job(flags=["fee_requested"]), {"fit": "high"})[0] == "low"
    assert gate(job(), {"fit": "high", "web_dev": True})[0] == "low"
    assert gate(job(active=False), {"fit": "high"})[0] == "low"


def test_model_verdict_passes_through_when_no_rule_applies():
    assert gate(job(experience={"min": 1}), {"fit": "medium", "reason": "adjacent"}) == ("medium", "adjacent")


# ---- /rank: input shape and the "never score from a title" rule (no network) ----

def _run_rank(tmp_path, jobs, monkeypatch):
    import json
    import types

    import gemini_tasks

    calls = []

    def fake_json(prompt, task):
        calls.append(prompt)
        keys = [json.loads(l)["key"] for l in prompt.split("<jobs>")[-1].splitlines() if l.startswith("{")]
        return [{"key": k, "scores": {"technical": 70, "experience": 80, "behavioral": 60, "career": 65},
                 "strengths": ["a"], "gaps": ["b"]} for k in keys]

    monkeypatch.setattr(gemini_tasks, "gemini_json", fake_json)
    src, out = tmp_path / "in.json", tmp_path / "out.json"
    src.write_text(json.dumps(jobs))
    rc = gemini_tasks.cmd_rank(types.SimpleNamespace(jobs=str(src), out=str(out), workers=1))
    return rc, json.loads(out.read_text()), calls


def test_rank_accepts_the_candidates_object_and_skips_jobs_without_text(tmp_path, monkeypatch):
    jobs = {"selected": [
        {"key": "a_with-text", "title": "Backend Engineer", "company": "A", "description": "Python and Java services", "experience": {"min": 1}},
        {"key": "b_title-only", "title": "Security Engineer", "company": "B"},
    ]}
    rc, results, calls = _run_rank(tmp_path, jobs, monkeypatch)
    assert rc == 2  # one job left unscored
    assert [r["key"] for r in results] == ["a_with-text"]
    assert all("b_title-only" not in c for c in calls)


def test_rank_still_marks_a_closed_posting_expired(tmp_path, monkeypatch):
    jobs = [{"key": "c_closed", "title": "Engineer", "company": "C", "description": "", "active": False}]
    rc, results, _ = _run_rank(tmp_path, jobs, monkeypatch)
    assert rc == 0
    assert results == [{"key": "c_closed", "status": "expired"}]
