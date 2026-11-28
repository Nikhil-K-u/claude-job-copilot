"""Static rules of tools/page_digest/vet_url.py (no network, no LLM)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "page_digest"))

import vet_url  # noqa: E402


def test_known_hosts_match_on_suffix_only():
    assert vet_url.suffix_match("www.linkedin.com", vet_url.KNOWN) == "linkedin.com"
    assert vet_url.suffix_match("citi.wd5.myworkdayjobs.com", vet_url.KNOWN) == "myworkdayjobs.com"
    # look-alikes must not pass as the real thing
    assert vet_url.suffix_match("greenhouse.io.evil.com", vet_url.KNOWN) is None
    assert vet_url.suffix_match("evil-greenhouse.io", vet_url.KNOWN) is None
    assert vet_url.suffix_match("notlinkedin.com", vet_url.KNOWN) is None


def test_registrable_domain():
    assert vet_url.registrable("jobs.weekday.works") == "weekday.works"
    assert vet_url.registrable("careers.example.co.in") == "example.co.in"


def test_known_host_is_safe_without_fetch():
    out = vet_url.vet("https://www.naukri.com/job-listings-x", use_llm=False, refresh=False, key=None, models=[])
    assert out["verdict"] == "safe" and out["source"] == "known"
    assert "never fetched" in out["reasons"][0]


def test_hard_rules_block():
    assert vet_url.rules_verdict({"scheme": "https", "host_is_ip": True})["verdict"] == "block"
    assert vet_url.rules_verdict({"scheme": "https", "punycode_host": True})["verdict"] == "block"


def test_soft_rules_caution():
    v = vet_url.rules_verdict({"scheme": "https", "scam_keywords": ["registration fee"], "domain_age_days": 12})
    assert v["verdict"] == "caution" and len(v["reasons"]) == 2
    assert vet_url.rules_verdict({"scheme": "http"})["verdict"] == "caution"
    assert vet_url.rules_verdict({"scheme": "https", "uses_ats_brand_name_on_other_domain": ["taleo"]})["verdict"] == "caution"


def test_clean_page_is_safe():
    v = vet_url.rules_verdict({"scheme": "https", "domain_age_days": 2000, "obfuscation_hits": 0})
    assert v["verdict"] == "safe"
