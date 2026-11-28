import datetime as dt
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools" / "outreach"))
import outreach as o  # noqa: E402

TODAY = dt.date(2026, 11, 28)


def row(company, status="applied", date="2026-11-27", contact="", role_type="security", role="Engineer"):
    return {"company": company, "status": status, "date": date, "contact_person": contact,
            "role_type": role_type, "role": role, "source": ""}


def test_render_fits_300_with_long_name():
    for company in o.SEEDED:
        note = o.render(o.templates_for(company.title(), "Associate Software Engineer", "security"),
                        "Venkatasubramanian Iyer")
        assert len(note) <= o.NOTE_LIMIT
        assert "{name}" not in note


def test_render_falls_back_when_first_too_long():
    tpls = ["Hi {name}, " + "x" * 300, "Hi {name}, short"]
    assert o.render(tpls, "Bob") == "Hi Bob, short"


def test_render_rejects_banned_words():
    with pytest.raises(ValueError):
        o.render(["Hi {name}, I built it solo."], "A")


def test_all_generated_templates_clean():
    for track in o.PITCH:
        for t in o.templates_for("Acme", "Associate Engineer (Pune)", track):
            assert not o.BANNED.search(t)


def test_plan_filters_and_dedups():
    rows = [row("Acme"), row("Acme"), row("Old", date="2026-10-01"),
            row("Skip", status="skipped"), row("Has", contact="X"), row("Done")]
    sent = [{"company": "Done", "status": "sent"}]
    q = o.plan(rows, sent, days=10, today=TODAY)
    assert [x["company"] for x in q] == ["Acme"]


def test_quota_caps():
    sent = [{"date": "2026-11-28", "status": "sent"}] * o.DAILY_CAP
    assert o.quota(sent, TODAY)["today_left"] == 0
    assert o.quota([], TODAY)["today_left"] == o.DAILY_CAP


def test_already_sent_normalises_url():
    sent = [{"profile_url": "https://www.linkedin.com/in/abc/"}]
    assert o.already_sent("https://www.linkedin.com/in/abc?miniProfile=1", sent)
    assert not o.already_sent("https://www.linkedin.com/in/xyz", sent)


def test_log_writes_contact(tmp_path):
    tr = tmp_path / "t.csv"
    tr.write_text("date,company,status,contact_person,notes\n2026-11-27,Acme,applied,,x\n")
    log = tmp_path / "s.jsonl"
    o.log_result({"company": "Acme", "name": "Pat Q", "profile_url": "u", "status": "sent"}, tr, log)
    assert "Pat Q (u)" in tr.read_text()
    assert log.read_text().count("\n") == 1
