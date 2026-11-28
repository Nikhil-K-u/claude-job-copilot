#!/usr/bin/env python3
"""The one source of form-filling facts, built from 01-candidate-profile.md (2026-10-05).

Before this, the facts lived in four hand-copied lists (this server's WORK_FACTS, easy-apply.md,
portal-apply.md, the profile) that disagreed: "Skills NOT held: answer No" against the profile's
"Yes to every skill", Java 1 year against 2, a fixed start date against "60 days from today".
Now everything reads the profile:

  identity()  -> exact values for name / contact / address / education / employer fields. These
                 are filled locally by the autofill and never sent to Gemini.
  llm_facts() -> the profile's "Standard application-form answers" section (identifiers redacted)
                 plus a work/education summary: what Gemini answers screening questions from.

Run `python3 tools/page_digest/form_facts.py` to print both (the agents' screening-answer
reference; identifiers are printed, the key is not involved).
"""
from __future__ import annotations

import datetime as dt
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[2]
PROFILE = ROOT / ".claude" / "skills" / "job-application-assistant" / "01-candidate-profile.md"
NOTICE_DAYS = 60


def _profile() -> str:
    try:
        return PROFILE.read_text()
    except OSError:
        return ""


def _field(text: str, name: str) -> str:
    m = re.search(rf"\*\*{re.escape(name)}:\*\*\s*(.+)", text)
    return m.group(1).strip() if m else ""


def identity() -> dict:
    """Exact answers for identifying fields. Parsed from the profile where it states them."""
    p = _profile()
    phone = re.sub(r"[^\d+]", "", _field(p, "Phone")) or "+00 0000000000"
    start = dt.date.today() + dt.timedelta(days=NOTICE_DAYS)
    # Fill these in for yourself (or state them in 01-candidate-profile.md where parsed above).
    return {
        "first_name": "[FIRST]", "last_name": "[LAST]", "full_name": "[YOUR_NAME]", "middle_name": "",
        "email": _field(p, "Email") or "you@example.com",
        "phone": phone, "phone_national": phone[-10:], "phone_cc": "+00",
        "linkedin": _field(p, "LinkedIn") or "https://www.linkedin.com/in/yourprofile",
        "github": _field(p, "GitHub") or "https://github.com/yourusername",
        "website": _field(p, "Portfolio") or "https://yourname.github.io",
        "address": "[STREET]", "full_address": "[STREET], [CITY], [STATE] [ZIP], [COUNTRY]", "city": "[CITY]", "state": "[STATE]", "zip": "[ZIP]", "country": "[COUNTRY]",
        "location": "[CITY], [STATE], [COUNTRY]",
        "permanent_address": "[PERMANENT_ADDRESS]",
        "dob": "[YYYY-MM-DD]", "gender": "[GENDER]", "nationality": "[NATIONALITY]",
        "current_company": "[CURRENT_EMPLOYER]", "current_title": "[CURRENT_TITLE]",
        "school": "[UNIVERSITY]", "degree": "[DEGREE]", "discipline": "[DISCIPLINE]",
        "edu_start": "[YYYY]", "edu_end": "[YYYY]", "cgpa": "[CGPA]",
        "current_ctc": "[CURRENT_CTC]", "expected_ctc": "[EXPECTED_CTC]", "notice_days": str(NOTICE_DAYS),
        "start_date": start.isoformat(), "start_date_text": start.strftime("%d %b %Y"),
        "years_experience": "[YEARS]", "currency": "[CURRENCY]",
    }


WORK = """Work history: [TITLE], [EMPLOYER], [CITY], [START] - present (current job); [EARLIER ROLES].
Education: [DEGREE], [UNIVERSITY], [START] - [END], [GRADE].
Certifications: [CERTIFICATIONS].
Skills used at work: [SKILLS].
Project-level skills: [PROJECT_SKILLS].
Total experience: [YEARS] years. Numeric "years of X" fields: [PER-SKILL YEARS].
Yes/no "do you have / know X" questions: answer truthfully from the skills above.
Free-text essays (why this company, cover letter, describe a project): put under "ask" - the agent writes those.
Notice period [NOTICE]. Earliest start date: {start}.
Current CTC [CURRENT_CTC]. Expected CTC [EXPECTED_CTC] unless the caller gives a company-specific figure.
Location: [CITY]; relocation / work-mode preferences: [PREFERENCES].
Work authorization / visa sponsorship: [AUTHORIZATION].
Languages: [LANGUAGES].
How did you hear about us: the posting's source (given as SOURCE below, else "LinkedIn")."""

_REDACT = re.compile(r"(Address|Permanent address|Emails?|Date of birth|Phone)\b[^.;\n]*", re.I)


def llm_facts(source: str = "", expected: str = "") -> str:
    """Facts for Gemini: the profile's form-answer section, identifiers redacted, plus WORK."""
    keep = []
    for line in _profile().splitlines():
        s = line.strip()
        if re.match(r"- \*\*(Status|Constraints|Compensation):", s) or line.startswith("  - "):
            keep.append(_REDACT.sub(lambda m: m.group(1) + ": [agent fills]", s))
        if line.startswith("### Languages"):
            break
    start = identity()["start_date_text"]
    today = dt.date.today()
    facts = (f"TODAY: {today.isoformat()} ({today.strftime('%d %b %Y')}). Use it for any date the form asks to sign.\n"
             + WORK.replace("{start}", start) + "\n" + "\n".join(keep))
    if source:
        facts += f"\nSOURCE: {source}"
    if expected:
        facts += f"\nExpected CTC for this company: {expected}"
    facts = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "[email]", facts)
    return re.sub(r"\b\d{10}\b|\b\d{6}\b(?! INR)", "[number]", facts)


# --------------------------------------------------------------- local field matching
# (regex on label + name + id + autocomplete, identity key, how to fill). First match wins.
_RULES = [
    (r"\b(first|given|fore)[ _-]?name\b|^fname$|autocomplete=given-name", "first_name"),
    (r"\b(last|family|sur)[ _-]?name\b|^lname$|surname|autocomplete=family-name", "last_name"),
    (r"\bmiddle[ _-]?name\b", "middle_name"),
    (r"\b(full|legal|your|candidate)[ _-]?name\b|^name\b|autocomplete=name\b", "full_name"),
    (r"e-?mail", "email"),
    (r"country[ _-]?code|dial[ _-]?code|phone[ _-]?code", "phone_cc"),
    (r"phone|mobile|contact[ _-]?(no|number)|whatsapp|autocomplete=tel", "phone"),
    (r"linked[ _-]?in", "linkedin"),
    (r"git[ _-]?hub", "github"),
    (r"portfolio|personal (web)?site|website|blog|\burl\b", "website"),
    (r"permanent[ _-]?address", "permanent_address"),
    (r"(mailing|full|complete|residential|home|current)[ _-]?address", "full_address"),
    (r"(zip|postal|pin)[ _-]?(code)?\b|post[ _-]?code", "zip"),
    (r"\bcity\b|\btown\b", "city"),
    (r"\bstate\b|province|region", "state"),
    (r"current[ _-]?location|where are you (currently )?(located|based)|^location\b", "location"),
    (r"address", "address"),
    (r"\bcountry\b(?!.*(code|birth|citizen))", "country"),
    (r"date[ _-]?of[ _-]?birth|\bdob\b|birth[ _-]?date", "dob"),
    (r"(current|present|most recent)[ _-]?(company|employer|organi[sz]ation)", "current_company"),
    (r"(current|present|most recent)[ _-]?(job[ _-]?)?(title|designation|role|position)", "current_title"),
    (r"\b(school|university|college|institut)", "school"),
    (r"currency", "currency"),
]
_NEVER = re.compile(r"password|aadhaar|aadhar|\bpan\b|passport|ssn|social security|otp|captcha|card number|cvv|account number|ifsc", re.I)


def local_key(field: dict) -> str | None:
    """Identity key for a field, or None when Gemini should answer it. Long questions never match."""
    label = (field.get("label") or "").strip()
    hay = " ".join(filter(None, [label, field.get("name"), field.get("fid"),
                                 "autocomplete=" + field["ac"] if field.get("ac") else ""])).lower()
    # Sensitivity from label/name/id only: sites put autocomplete="new-password" on plain fields
    # (TurboHire's phone box) just to stop browser autofill.
    if is_sensitive(field) or len(label) > 70 or field.get("kind", field.get("type")) in ("checkbox", "checks", "radio", "file", "textarea"):
        return None
    for rx, key in _RULES:
        if re.search(rx, hay):
            return key
    return None


def is_sensitive(field: dict) -> bool:
    return bool(_NEVER.search(" ".join(filter(None, [field.get("label"), field.get("name"), field.get("fid")]))))


if __name__ == "__main__":
    print(json.dumps(identity(), indent=1))
    print()
    print(llm_facts())
