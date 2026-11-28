# Fit rubric for Gemini triage (tools/gemini_tasks.py)

Compact, non-identifying summary of the candidate. Source of truth stays `CLAUDE.md` and
`.claude/skills/job-application-assistant/04-job-evaluation.md`; update this file when those change.

## Candidate
- [EXPERIENCE SUMMARY: years, company type, degree, location, work authorization]
- Strong: [CORE SKILLS]
- Working knowledge: [SECONDARY SKILLS]
- Certificates only, no professional experience: [CERTIFICATIONS]
- Does not have: [SKILLS YOU LACK]

## Wants
- First choice: AI / GenAI / LLM application engineering, and security roles (AI security, security automation, SOC, AppSec, cloud security) at entry level.
- Also good: backend (Java/Python), platform, integration, data or cloud engineering as a stepping stone.
- Target pay: [TARGET PAY].
- Pay counts only when the posting states a figure (a range topping out well below the target lowers the score). If pay is not stated, ignore it completely: never guess pay from the company's name, size or type. Large IT services firms (HCLTech, TCS, Infosys, Wipro, Accenture...) run high-pay fresher and GenAI tracks, so they get scored on the role like anyone else.

## Hard rules (these make a job `low`)
- Asks 3 or more years of experience.
- Graded above entry level: Engineer II / SDE-2 / L2 / Senior / Lead / Staff / Senior Associate / Specialist 3.
- Web development, frontend, UI or mostly-frontend full-stack roles.
- Sales, support, QA-only, data-entry, recruiter, or non-engineering roles.
- A fee, deposit, or WhatsApp/Telegram-only contact. Any visa, processing or relocation fee is a scam signal.
- Requires a spoken language you do not speak (see your Languages table) (German, Dutch, French, Japanese...).
- Abroad (`abroad: true`) and the posting says it will not sponsor, or wants existing right to work there (flag `no_sponsorship`).
- Remote, but only for residents of another country or region (flag `remote_region_restricted`).
- Must-have skills mostly from the "does not have" list.

## Bands
- `high`: entry level (0-2 years asked), and the core work is in the Strong or Wants lists.
- `medium`: asks exactly 2 years; or adjacent work (SOC analyst, data, research-heavy ML); or one important gap; or the experience asked is not stated and the role looks more senior than entry.
- `low`: any hard rule, or a weak match.
