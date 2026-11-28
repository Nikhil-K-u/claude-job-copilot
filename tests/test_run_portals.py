"""tools/run_portals.py: network-error retries and --retry-failed detection (2026-10-19 DNS outage)."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import run_portals as rp  # noqa: E402


def _page(n):
    return {"meta": {}, "results": [{"url": f"u{i}"} for i in range(n)]}


def test_paged_retries_dns_error_then_succeeds(monkeypatch):
    calls = []
    monkeypatch.setattr(rp.time, "sleep", lambda s: None)

    def fake(portal, args):
        calls.append(args)
        if len(calls) == 1:
            raise RuntimeError('{"error":"getaddrinfo ENOTFOUND www.instahyre.com","code":"SEARCH_FAILED"}')
        return _page(3)

    monkeypatch.setattr(rp, "cli", fake)
    out = rp.paged("instahyre-search", ["search"], 10, 1, "java")
    assert out["meta"]["fetched"] == 3
    assert "errors" not in out["meta"]
    assert len(calls) == 2


def test_paged_gives_up_after_backoff_and_marks_net_failed(monkeypatch):
    monkeypatch.setattr(rp.time, "sleep", lambda s: None)
    monkeypatch.setattr(rp, "cli", lambda p, a: (_ for _ in ()).throw(RuntimeError("The operation timed out.")))
    out = rp.paged("linkedin-search", ["search"], 10, 3, "q")
    assert out["meta"]["fetched"] == 0
    assert rp.net_failed(out["meta"])


def test_non_network_error_is_not_retried(monkeypatch):
    calls = []
    monkeypatch.setattr(rp.time, "sleep", lambda s: None)

    def fake(portal, args):
        calls.append(1)
        raise RuntimeError("unknown flag --foo")

    monkeypatch.setattr(rp, "cli", fake)
    out = rp.paged("weekday-search", ["search"], 10, 1, "q")
    assert len(calls) == 1
    assert not rp.net_failed(out["meta"])


def test_ats_majority_network_errors_count_as_failed():
    outage = {"companies": 4, "errors": [{"company": c, "error": "getaddrinfo ENOTFOUND boards-api.greenhouse.io"}
                                         for c in "ABC"]}
    one_bad_board = {"companies": 100, "errors": [{"company": "X", "error": "HTTP 404"}]}
    assert rp.net_failed(outage)
    assert not rp.net_failed(one_bad_board)


def test_failed_files_lists_only_network_failures(tmp_path):
    good = {"meta": {"portal": "linkedin-search", "fetched": 25}, "results": []}
    empty = {"meta": {"portal": "weekday-search", "fetched": 0}, "results": []}
    dns = {"meta": {"portal": "weekday-search", "errors": ["page 1: getaddrinfo ENOTFOUND jobs.weekday.works"]}, "results": []}
    for name, d in [("li_01.json", good), ("wk_01.json", empty), ("wk_02.json", dns)]:
        (tmp_path / name).write_text(json.dumps(d))
    (tmp_path / "pool.json").write_text(json.dumps({"meta": {"total": 1}}))
    assert rp.failed_files(tmp_path) == {"wk_02.json"}
