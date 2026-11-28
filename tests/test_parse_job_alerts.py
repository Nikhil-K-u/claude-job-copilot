"""Tests for tools/parse_job_alerts.py against real-format (token-stripped) alert emails."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from parse_job_alerts import parse_messages  # noqa: E402

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "job_alerts.json").read_text(encoding="utf-8"))


def _by_url_suffix(results, suffix):
    return next(r for r in results if r["url"].endswith(suffix))


def test_counts_and_unparsed():
    out = parse_messages(FIXTURE)
    assert out["meta"]["emails"] == 3
    assert out["meta"]["count"] == 6
    assert [u["email_id"] for u in out["meta"]["unparsed"]] == ["m3"]


def test_naukri_card_from_slug():
    r = _by_url_suffix(parse_messages(FIXTURE)["results"], "310726018300")
    assert r["title"] == "Software Development Engineer 1"
    assert r["company"] == "Sunrise Biztech Systems"
    assert r["location"] == "Hyderabad"
    assert r["experience"] == "0-2 yrs"
    assert r["portal"] == "email-naukri"


def test_naukri_explicit_title_card():
    r = _by_url_suffix(parse_messages(FIXTURE)["results"], "240926041126")
    assert r["title"] == "Junior Data Engineer at A FinTech Company"
    assert r["company"] == "Talentzo Delhi"
    assert r["location"] == "Remote"
    assert r["parse_confidence"] == "high"


def test_naukri_truncated_company_still_cuts_title():
    r = _by_url_suffix(parse_messages(FIXTURE)["results"], "240926503892")
    assert r["title"] == "Trainee Software Engineer"


def test_linkedin_blocks_skip_badges():
    rs = [r for r in parse_messages(FIXTURE)["results"] if r["portal"] == "email-linkedin"]
    assert [r["title"] for r in rs] == ["AI/ML Engineer", "AI Engineer - Generative AI (Remote)"]
    assert rs[1]["company"] == "Hired"
    assert rs[0]["url"] == "https://www.linkedin.com/jobs/view/4464202148"


def test_urls_carry_no_tracking_tokens():
    for r in parse_messages(FIXTURE)["results"]:
        assert "?" not in r["url"]
