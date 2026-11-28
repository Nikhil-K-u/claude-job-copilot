"""Tests for tools/pool_jobs.py (offline: temp files only)."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from pool_jobs import canonical_url, norm_key, url_rank  # noqa: E402

CFG = json.loads((ROOT / ".claude/skills/job-scraper/filters.json").read_text())


def run(*args):
    r = subprocess.run([sys.executable, str(ROOT / "tools/pool_jobs.py"), *args], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r


def write(d, name, obj):
    p = Path(d) / name
    p.write_text(json.dumps(obj))
    return str(p)


def test_canonical_url_strips_tracking():
    assert canonical_url("https://job-boards.greenhouse.io/x/jobs/1?utm_source=freehire.me&gh_jid=1#top") == "https://job-boards.greenhouse.io/x/jobs/1?gh_jid=1"


def test_norm_key_survives_punctuation_and_suffixes():
    assert norm_key("Pragmatike", "Backend Engineer (Go) – AI Security Platform") == norm_key("pragmatike", "Backend Engineer Go – Ai Security Platform")
    assert norm_key("Zensar Technologies", "Security Engineer") == norm_key("Zensar", "Security Engineer")
    assert norm_key("Synthires", "Security Software Engineer – Backend (Remote | $30–$100/hr)") == norm_key("Synthires", "Security Software Engineer – Backend")


def test_url_rank_direct_beats_board_beats_mirror():
    assert url_rank("https://jobs.lever.co/hevodata/1", CFG) == 3
    assert url_rank("https://careers.example.com/job/1", CFG) == 3
    assert url_rank("https://in.linkedin.com/jobs/view/1", CFG) == 2
    assert url_rank("https://jobs.weekday.works/x-wkdy1", CFG) == 1


def test_pool_merges_mirrors_keeps_direct_url_and_flags_cross_listing():
    with tempfile.TemporaryDirectory() as d:
        seen = write(d, "seen.json", {"seen": {}})
        write(d, "wk.json", {"results": [
            {"id": "a", "title": "Backend Engineer Go – Ai Security Platform", "company": "Pragmatike", "location": "Mumbai", "url": "https://jobs.weekday.works/backend-engineer-go-at-pragmatike-wkdy1"},
            {"id": "b", "title": "GenAI Engineer", "company": "weekday-1", "location": "Pune, India", "url": "https://jobs.weekday.works/genai-engineer-wkdy2"},
        ]})
        write(d, "fh.json", {"results": [
            {"id": "c", "title": "Backend Engineer (Go) – AI Security Platform", "company": "Pragmatike", "location": "Mumbai, India", "url": "https://jobs.ashbyhq.com/pragmatike/abc?utm_source=freehire.me"},
            {"id": "d", "title": "GenAI Engineer", "company": "Acme AI", "location": "Pune", "url": "https://acme.ai/careers/genai"},
            {"id": "e", "title": "Senior Security Engineer", "company": "X", "location": "Bengaluru", "url": "https://x.com/j/1"},
            {"id": "f", "title": "Security Engineer", "company": "Y", "location": "Austin, TX", "url": "https://y.com/j/1"},
        ]})
        out = str(Path(d) / "pool.json")
        run("pool", "--input", f"weekday-search={d}/wk.json", "--input", f"freehire-search={d}/fh.json", "--seen", seen, "--out", out)
        pool = json.loads(Path(out).read_text())
        cands = {c["company"]: c for c in pool["candidates"]}
        assert cands["Pragmatike"]["url"].startswith("https://jobs.ashbyhq.com/")          # direct ATS wins
        assert cands["Pragmatike"]["alt_urls"] == ["https://jobs.weekday.works/backend-engineer-go-at-pragmatike-wkdy1"]
        assert cands["Pragmatike"]["portals"] == ["freehire-search", "weekday-search"]
        assert "agency_copies" in cands["Acme AI"]["cross_listing"]                       # direct side of a cross-listing
        assert cands["weekday-1"]["cross_listing"]["likely_employer"] == ["Acme AI"]       # agency side
        reasons = {c["company"]: c["reject_reason"] for c in pool["filtered"]}
        assert reasons["X"].startswith("title: excluded keyword")
        assert cands["Y"]["abroad"] is True                                                # abroad_policy "tag": kept, tagged
        assert "abroad" not in cands["Acme AI"]


def test_seen_match_by_alt_url_and_norm_key_and_upgrade():
    with tempfile.TemporaryDirectory() as d:
        seen = write(d, "seen.json", {"seen": {
            "k1": {"title": "Junior AI Engineer", "company": "WonderBotz", "url": "https://in.linkedin.com/jobs/view/1", "alt_urls": []},
            "k2": {"title": "Security Engineer - Identity and Access ", "company": "Rubrik", "url": "https://rubrik.com/job/8220011", "alt_urls": ["https://jobs.weekday.works/rubrik-wkdy9"]},
        }})
        write(d, "in.json", {"results": [
            {"title": "Junior AI Engineer", "company": "WonderBotz", "url": "https://wonderbotz.applytojob.com/apply/R1?utm_source=freehire.me"},
            {"title": "Security Engineer Identity And Access", "company": "Rubrik", "url": "https://jobs.weekday.works/rubrik-wkdy9"},
        ]})
        out = str(Path(d) / "pool.json")
        run("pool", "--input", f"freehire-search={d}/in.json", "--seen", seen, "--out", out)
        pool = json.loads(Path(out).read_text())
        assert pool["meta"]["new"] == 0 and pool["meta"]["duplicates_of_seen"] == 2
        up = {u["key"]: u for u in pool["upgrades"]}
        assert up["k1"]["better_url"].startswith("https://wonderbotz.applytojob.com/")   # board -> direct upgrade
        assert "k2" not in up                                                             # nothing better, nothing new

        run("store", "--pool", out, "--date", "2026-09-28", "--seen", seen)
        stored = json.loads(Path(seen).read_text())["seen"]
        assert stored["k1"]["url"].startswith("https://wonderbotz.applytojob.com/")
        assert stored["k1"]["alt_urls"] == ["https://in.linkedin.com/jobs/view/1"]


def test_store_writes_new_records_with_fits_and_reasons():
    with tempfile.TemporaryDirectory() as d:
        seen = write(d, "seen.json", {"seen": {}})
        write(d, "in.json", {"results": [
            {"id": "1", "title": "Associate Software Engineer", "company": "ReliaQuest", "location": "Pune", "url": "https://reliaquest.com/j/1", "date": "2026-09-19"},
            {"id": "2", "title": "Staff Engineer", "company": "Z", "location": "Pune", "url": "https://z.com/j/2"},
        ]})
        out = str(Path(d) / "pool.json")
        run("pool", "--input", f"linkedin-search={d}/in.json", "--seen", seen, "--out", out)
        fits = write(d, "fits.json", {"https://reliaquest.com/j/1": "high"})
        enriched = write(d, "enr.json", [{"url": "https://reliaquest.com/j/1", "experience": {"min": 0}, "flags": ["fresher_ok"], "active": True, "deadline": None}])
        run("store", "--pool", out, "--fits", fits, "--enriched", enriched, "--date", "2026-09-28", "--seen", seen)
        s = list(json.loads(Path(seen).read_text())["seen"].values())
        rq = next(v for v in s if v["company"] == "ReliaQuest")
        assert (rq["fit"], rq["status"], rq["experience_min"], rq["posted_date"]) == ("high", "new", 0, "2026-09-19")
        z = next(v for v in s if v["company"] == "Z")
        assert (z["fit"], z["status"]) == ("low", "skipped") and z["skip_reason"].startswith("title:")


def test_store_prefers_detail_apply_url_over_mirror():
    with tempfile.TemporaryDirectory() as d:
        seen = write(d, "seen.json", {"seen": {}})
        write(d, "in.json", {"results": [{"title": "AI Security Developer", "company": "Cosmipher Tech Labs", "location": "Hyderabad", "url": "https://jobs.weekday.works/ai-security-developer-at-cosmipher-wkdy1"}]})
        out = str(Path(d) / "pool.json")
        run("pool", "--input", f"weekday-search={d}/in.json", "--seen", seen, "--out", out)
        enriched = write(d, "enr.json", [{"url": "https://jobs.weekday.works/ai-security-developer-at-cosmipher-wkdy1", "apply_url": "https://www.linkedin.com/jobs/view/ai-security-developer-at-cosmipher-4465771210"}])
        run("store", "--pool", out, "--enriched", enriched, "--date", "2026-09-28", "--seen", seen)
        v = next(iter(json.loads(Path(seen).read_text())["seen"].values()))
        assert v["url"].startswith("https://www.linkedin.com/")            # board (2) beats mirror (1)
        assert v["alt_urls"] == ["https://jobs.weekday.works/ai-security-developer-at-cosmipher-wkdy1"]


def test_abroad_policy_tag_keeps_abroad_postings_as_tagged_candidates():
    from pool_jobs import Filters
    f = Filters(CFG)
    assert CFG["abroad_policy"] == "tag"
    rec = lambda loc: {"title": "AI Engineer", "location": loc}
    assert f.reject_reason(rec("Germany (Remote)")) is None and f.is_abroad(rec("Germany (Remote)"))
    assert f.is_abroad(rec("Austin, TX"))
    assert not f.is_abroad(rec("India (Remote)"))
    assert not f.is_abroad(rec("Remote"))
    assert not f.is_abroad(rec("London, United Kingdom; Bengaluru, Karnataka"))
    assert f.reject_reason({"title": "Senior AI Engineer", "location": "Berlin, Germany"}).startswith("title:")


def test_remote_abroad_is_filtered_but_remote_india_is_kept():
    from pool_jobs import Filters
    f = Filters({**CFG, "abroad_policy": "reject"})
    rec = lambda loc: {"title": "AI Engineer", "location": loc}
    assert f.reject_reason(rec("Germany (Remote)")).startswith("location:")
    assert f.reject_reason(rec("Greater London, England, United Kingdom (Remote)")).startswith("location:")
    assert f.reject_reason(rec("India (Remote)")) is None
    assert f.reject_reason(rec("Pune/Pimpri-Chinchwad Area (Remote)")) is None
    assert f.reject_reason(rec("Remote")) is None
    assert f.reject_reason(rec("London, United Kingdom; Bengaluru, Karnataka")) is None
