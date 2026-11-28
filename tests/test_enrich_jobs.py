"""Tests for tools/enrich_jobs.py experience extraction and flags (offline)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from enrich_jobs import abroad_flags, extract_experience, flags_for, non_english  # noqa: E402


def test_title_range_wins_and_body_conflict_is_flagged():
    e = extract_experience("Software Engineer (1 - 2 years of experience in Python)", "Basic Qualifications: - 3+ years of relevant work experience.")
    assert (e["min"], e["max"], e["source"], e["conflict"]) == (1, 2, "title", True)


def test_degree_or_years_means_degree_alone_qualifies():
    e = extract_experience("Associate Cybersecurity Analyst", "Basic Qualifications: - Bachelors degree OR 3+ years of relevant work experience.")
    assert e["min"] == 0


def test_flattened_bullets_are_split():
    desc = "Required qualifications - 5+ years of software engineering experience - Working knowledge of AI"
    assert extract_experience("AI Security Engineer", desc)["min"] == 5


def test_or_more_years():
    assert extract_experience("Analyst", "3 or more years of in-depth IT security experience")["min"] == 3


def test_noise_is_ignored():
    assert extract_experience("Engineer", "Company founded 25 years ago. Programs may be 2+ years.")["min"] is None


def test_required_floor_beats_preferred():
    e = extract_experience("Engineer", "- 2+ years of experience in IT. Preferred: 5+ years of experience in security.")
    assert e["min"] == 2


def test_fresher_wording():
    assert extract_experience("Java Backend Engineer-Fresher", "")["min"] == 0


def test_slug_fallback_for_email_sources():
    e = extract_experience("SDE 1", None, "0-2 yrs")
    assert (e["min"], e["max"], e["source"]) == (0, 2, "slug")


def test_flags():
    job = {"url": "https://t.me/cs_algo/21037"}
    f = flags_for(job, "Work in a 24x7 SOC with rotational shifts. Immediate joiners preferred. Service agreement of 2 years.")
    assert {"rotational_shifts", "immediate_joiner", "service_bond", "telegram_or_whatsapp_link"} <= set(f)


def test_fee_flag_ignores_anti_fraud_boilerplate():
    boiler = "HPE and its recruitment agencies will never charge a candidate a registration fee, hiring fee, or any other fee."
    assert "fee_requested" not in flags_for({"url": "https://x"}, boiler)
    assert "fee_requested" in flags_for({"url": "https://x"}, "Selected candidates must pay a registration fee of Rs 2000.")


def test_sponsorship_three_states_and_negation():
    assert abroad_flags("We offer visa sponsorship and relocation support.") == ["visa_sponsorship"]
    assert abroad_flags("Visa sponsorship is not available.") == ["no_sponsorship"]
    assert abroad_flags("Unfortunately we are unable to sponsor visas for this role.") == ["no_sponsorship"]
    assert abroad_flags("Candidates must have the right to work in the UK.") == ["no_sponsorship"]
    assert abroad_flags("We provide relocation support. We do not offer sponsorship.") == ["no_sponsorship"]  # explicit no wins
    assert abroad_flags("Great team, Java, Spring.") == []


def test_remote_eligibility():
    assert abroad_flags("This is a remote role open to candidates in the US only.") == ["remote_region_restricted"]
    assert abroad_flags("Remote (EMEA). Must reside in Europe.") == ["remote_region_restricted"]
    assert abroad_flags("You must be based in India or anywhere in APAC.") == ["remote_anywhere"]
    assert abroad_flags("Work from anywhere in the world.") == ["remote_anywhere"]


def test_visa_fee_is_a_scam_flag_but_boilerplate_is_not():
    assert "fee_requested" in flags_for({}, "Pay the visa processing fee of 50000 INR before joining.")
    assert "fee_requested" not in flags_for({}, "We never charge a visa fee.")


def test_not_eligible_for_sponsorship_is_a_no_even_beside_relocation_help():
    # Aurora Energy Research graduate posting, 2026-10-18
    text = ("Under the current applicable immigration rules our Graduate Software Engineer roles are usually "
            "not eligible for Skilled Worker visa sponsorship. Please specify if any visa or relocation assistance "
            "will be required in the application form.")
    assert abroad_flags(text) == ["no_sponsorship"]


def test_posting_written_in_german_is_flagged_non_english():
    german = ("Du willst im dynamischen Umfeld des Online-Reisegeschäfts arbeiten und mit Generative AI Produkte bauen? "
              "In dieser Position lernst Du direkt von erfahrenen Führungskräften, arbeitest eng mit dem Director IT und "
              "weiteren Entscheidungsträgern zusammen. Wir bieten dir die Möglichkeit, mit der Gruppe und mit dem Team "
              "das Produkt in die Zukunft zu führen. Bei uns ist die Arbeit mit der KI und mit den Daten für die Reise "
              "das Wichtigste, und wir freuen uns auf die Bewerbung für die Stelle bei der Firma.")
    assert non_english(german)
    english = "We are hiring a backend engineer to work with our team. You will build APIs and the data platform for our customers."
    assert not non_english(english)
