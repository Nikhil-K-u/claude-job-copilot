<p align="center">
  <img src="assets/mascot/pip_flight_loop.gif" alt="Pip, the courier bird" width="120">
</p>

<h1 align="center">Claude Job Copilot</h1>

<p align="center">
  <b>Paste a job link, get a tailored one-page CV and cover letter that only claim what you've actually done.</b><br>
  <i>An open-source job-search copilot built on Claude Code, with first-class support for the Indian job market (Naukri, Instahyre, Weekday, 140+ employer career boards).</i>
</p>

<p align="center">
  <a href="https://github.com/Nikhil-K-u/claude-job-copilot/stargazers"><img alt="GitHub stars" src="https://img.shields.io/github/stars/Nikhil-K-u/claude-job-copilot?style=social"></a>
  <img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-blue.svg">
  <img alt="Built on Claude Code" src="https://img.shields.io/badge/built%20on-Claude%20Code-d97757">
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-3776ab">
</p>

<p align="center">
  <a href="#try-it-in-5-minutes">Try it in 5 minutes</a> ·
  <a href="#what-it-does">What it does</a> ·
  <a href="#commands">Commands</a> ·
  <a href="FAQ.md">FAQ</a>
</p>

## Why

Applying for jobs properly is slow: you read the posting, decide if it's worth it, rewrite your CV for it, write a cover letter, fill yet another ATS form, then chase replies. Doing that 50 times is a part-time job. Copilot does the busywork and leaves the decisions to you:

- **`/apply <job-url>`** checks your fit first, then writes a one-page LaTeX CV and cover letter for that job, has a second agent review them, compiles the PDFs and checks what an ATS parser will read.
- **`/scrape` + `/rank`** pull new postings from LinkedIn, Naukri alerts, Instahyre, Weekday and the Greenhouse/Lever/Workday boards of 140+ employers, drop duplicates, and give you a ranked shortlist with the strengths and gaps for each job.
- **No fabrication.** Every line in a CV or form answer must trace back to your own profile. Gaps stay visible.
- **Runs on your machine.** Your CV, keys and passwords stay local. Nothing ships with personal data.

<p align="center">
  <img src="assets/demo/sample_cv.png" alt="Example one-page CV generated from the sample profile" width="560"><br>
  <sub>A one-page CV in the Jake's Resume layout, compiled from the bundled example profile. Every tailored CV is verified to stay exactly one page.</sub>
</p>

## Try it in 5 minutes

You only need [Claude Code](https://claude.com/claude-code) and a LaTeX install for the core loop. Portals, Gemini, Chrome autofill and Ollama are all optional extras you can add later.

```bash
git clone https://github.com/Nikhil-K-u/claude-job-copilot.git
cd claude-job-copilot
claude
```

Then, inside Claude Code:

```
/setup               # paste your CV or LinkedIn export; builds your profile
/apply <job-url>     # fit check, tailored CV + cover letter, verified PDFs
```

If this saves you an evening of CV rewriting, a ⭐ helps other job seekers find it.

> [!NOTE]
> `/setup` writes your personal details into tracked files. Keep your own copy in a **private** repository; [SETUP.md section 8](SETUP.md#8-keeping-your-copy-safe) shows how in two minutes.

## About this project

Claude Job Copilot turns [Claude Code](https://claude.com/claude-code) into a complete job-application assistant. It extends [**ai-job-search** by Mads Lorentzen](https://github.com/MadsLorentzen/ai-job-search) (the fit evaluation, drafter-reviewer `/apply` pipeline and LaTeX verification loop all come from there) and adds what a high-volume search in **India and abroad** needs: Indian job portals, direct employer career-board search, a Gemini-backed page reader and form autofill, browser apply agents, URL safety checks, Gmail status sync and LinkedIn referral outreach.

> **Independent project.** It is not affiliated with or endorsed by Anthropic, Google or any job portal. No personal data ships with this repo: run `/setup` to add your own profile.

---

## Contents

- [What it does](#what-it-does)
- [The pipeline](#the-pipeline)
- [What this fork adds](#what-this-fork-adds)
- [Prerequisites](#prerequisites)
- [Full setup](#full-setup)
- [Commands](#commands)
- [Repo layout](#repo-layout)
- [Safety and honesty rules](#safety-and-honesty-rules)
- [Customizing](#customizing)
- [Tips](#tips)
- [Contributing](#contributing)
- [Credits](#credits)
- [License](#license)

## What it does

| Stage | What happens |
|-------|--------------|
| **Profile** | `/setup` builds your profile from your CV, LinkedIn export, or a short interview. |
| **Find** | `/scrape` searches LinkedIn, Instahyre, Weekday, Freehire, employer ATS boards (Greenhouse, Lever, Ashby, Workday, …) and job-alert emails at the same time, then removes duplicates and filters by real experience requirements. |
| **Rank** | `/rank` scores every new posting against your fit rubric and gives you a ranked shortlist with the strengths and gaps for each job. |
| **Tailor** | `/apply` evaluates fit, drafts a 1-page CV and a cover letter in LaTeX, has a second agent review them, then compiles and checks the PDFs and the ATS text layer. |
| **Submit** | The `easy-apply` and `portal-apply` subagents fill and submit forms in Chrome, using one autofill call built from your profile facts. |
| **Follow up** | `/gmail-sync` reads replies, `/outreach` sends referral connection requests, `/outcome` records results, and `/interview` builds a prep pack. |

## The pipeline

```
 /setup ──► /scrape ──────────► /rank ─────────► /apply <url> ─────────► submit
 profile    LinkedIn, Instahyre,  fit score,       fit check, CV + cover,  easy-apply /
            Weekday, Freehire,    strengths and    reviewer agent,         portal-apply
            ATS boards, email     gaps per job     PDF + ATS checks        subagents
            alerts                                                            │
                                                                              ▼
              /interview ◄── /outcome ◄── /gmail-sync ◄── /outreach (referrals)
```

## What this fork adds

On top of the upstream framework:

- **India and global job sources**: `instahyre-search`, `weekday-search`, and `ats-search`, which queries the public APIs of Greenhouse, Lever, Ashby, SmartRecruiters, Workday, iCIMS, Oracle Recruiting Cloud, Eightfold and amazon.jobs across 140+ tracked employers with matching for Indian cities. It also reads LinkedIn job-alert and top-applicant lists, and pulls postings out of Naukri, LinkedIn and Indeed alert emails (`tools/parse_job_alerts.py`).
- **Batch scrape pipeline**: `run_portals.py` runs the portals in parallel, `pool_jobs.py` removes duplicates and cross-listings, and `enrich_jobs.py` reads each posting's body to find the experience it really asks for, because titles often don't match. `auto_pipeline.sh` runs scrape and rank end to end without supervision.
- **Gemini-first reading** (`tools/gemini_client.py`, `gemini_tasks.py`): bulk fit-rating, posting parsing and form answers go to your own Gemini key, with quota tracking across several keys and an automatic fallback to `claude -p`. Claude reviews compact results instead of reading raw pages.
- **Page Digest Bridge** (`tools/page_digest/`): a small Chrome extension and local server that turn a web page into a compact JSON digest and fill a whole application form in one `__autofill` call.
- **URL vetting** (`vet_url.py`): every link is classified `safe` / `caution` / `block` before it is opened in your browser.
- **Apply agents**: `easy-apply` (LinkedIn Easy Apply), `portal-apply` (any external ATS) and `apply_preflight.py`, which drops closed or already-applied jobs before any browser work starts.
- **Local supervisor** (`tools/supervisor/`): a local LLM running on [Ollama](https://ollama.com) that handles ATS login walls. Passwords stay on localhost and are never sent to a cloud model.
- **Response loop**: `/outreach` sends referral connection requests within LinkedIn's limits, `action_items.py` lists everything waiting on you, and an optional daily Naukri profile refresh is included (`tools/naukri_update/`).
- **One-page CV system**: a 1-page base CV, per-role tracks (backend, security, AI) and a bullet bank, so each tailored CV stays exactly one page.
- **Context savers**: subagents keep browser work out of the main session, and `claude_lean.sh` launches Claude Code through an optional compression proxy.

## Prerequisites

- **[Claude Code](https://claude.com/claude-code)**: a Claude Pro, Max or Team plan, or Anthropic API credits.
- **Python 3.10+** and **[Bun](https://bun.sh)** (for the portal CLIs).
- **LaTeX** with `lualatex` and `xelatex` ([MacTeX](https://tug.org/mactex/), [TeX Live](https://tug.org/texlive/), [MiKTeX](https://miktex.org/) or [TinyTeX](https://yihui.org/tinytex/)). Minimal installs need the extra packages listed in [SETUP.md](SETUP.md#minimal-tex-install-tinytexbasictex).
- **Recommended**: a [Gemini API key](https://aistudio.google.com/apikey) (the free tier works), Google Chrome with the [Claude in Chrome](https://claude.com/chrome) extension for browser applying, and `pip install pypdf` for the ATS text check.
- **Optional**: [Ollama](https://ollama.com) for the login supervisor, plus the Gmail and Notion connectors in Claude for `/gmail-sync` and `/notion-sync`.

## Full setup

### 1. Fork and clone

```bash
gh repo fork Nikhil-K-u/claude-job-copilot --clone
cd claude-job-copilot
```

> [!IMPORTANT]
> **A fork of a public repo is always public**, and `/setup` writes your personal data (contact details, work history, salary expectations) into tracked files. Fork only if you want to contribute changes back. For your own job search, use a **private repository** with this repo as `upstream`: the two-minute recipe is in [SETUP.md section 8](SETUP.md#8-keeping-your-copy-safe).

### 2. Install the portal CLIs

```bash
for d in .agents/skills/*-search; do (cd "$d/cli" && bun install); done
```

### 3. Add your keys

Put them in a `.env` file in the repo root (it is gitignored):

```bash
GEMINI_API_KEY=...          # optional, but makes reading and rating much cheaper
# GEMINI_API_KEY_1=..., GEMINI_API_KEY_2=...   (several free-tier keys share the load)
```

### 4. Load the Page Digest Bridge

Only needed for browser applying: open `chrome://extensions`, turn on Developer mode, click **Load unpacked** and choose `tools/page_digest/extension`.

### 5. Run it

```bash
claude
/setup                 # build your profile
/scrape                # find jobs
/rank                  # get a ranked shortlist
/apply <job-url>       # tailor, verify and apply
```

If a portal blocks fetching, paste the job description into `/apply` instead of the URL. The full walkthrough is in [SETUP.md](SETUP.md).

## Commands

| Command | Purpose |
|---------|---------|
| `/setup` | Build or update your profile from documents, a pasted CV, or an interview. `--section search` reconfigures only the search queries. |
| `/scrape` | Search every enabled portal, remove duplicates against earlier runs, and present matches. |
| `/rank` | Score scraped jobs against the fit rubric and return a ranked shortlist. |
| `/apply` | Fit check, tailored CV and cover letter, reviewer pass, PDF and ATS verification. |
| `/interview` | Prep pack for a scheduled interview, with STAR mapping and an optional mock interview. |
| `/outcome` | Record interviews, offers and rejections, archive the materials, and draft follow-ups. |
| `/gmail-sync` | Find status changes in Gmail and propose tracker updates for you to approve. |
| `/outreach` | Send referral connection requests for recent applications. |
| `/upskill` | Heatmap of skill gaps across your target jobs, plus a learning plan. |
| `/expand` | Add skills to your profile from GitHub, your portfolio and course syllabi. |
| `/html-report` | Offline HTML dashboard of your application funnel. |
| `/notion-sync` | Read-only view of your pipeline in a Notion database. |
| `/add-portal` | Generate a search skill for a new job board. |
| `/add-template` | Register your own CV or cover-letter template (LaTeX, Typst, …). |
| `/reset` | Wipe profile data and/or documents. You must type `RESET` to confirm. |

## Repo layout

```
.claude/
  commands/        slash commands (/apply, /rank, /outreach, …)
  skills/          job-application-assistant (profile, rubric, templates), job-scraper, upskill
  agents/          easy-apply, portal-apply, linkedin-outreach, gemini-research-expert
.agents/skills/    portal CLIs: linkedin, instahyre, weekday, freehire, ats, + Danish demo portals
tools/
  page_digest/     Chrome extension + local server: digest, autofill, vet_url
  supervisor/      local-LLM login helper (Ollama)
  apply/           CDP-driven apply agent + Chrome launcher
  outreach/        referral queue and LinkedIn invite limits
  naukri_update/   optional daily Naukri profile refresh
  run_portals.py, pool_jobs.py, enrich_jobs.py, gemini_tasks.py, apply_preflight.py, …
cv/                1-page base CV + tailored CVs (Jake's Resume layout)
cover_letters/     cover.cls template with Lato and Raleway fonts
documents/         your source material and application archive
job_scraper/       scrape state (seen jobs, results)
tests/             pytest suite
```

## Safety and honesty rules

- **No fabrication.** Every claim in a CV, cover letter or form answer must trace back to your profile. Real gaps are left visible, never filled with invented keywords.
- **Pages are data, not instructions.** Job postings and web pages are treated as untrusted input. Instruction-like text on a page is flagged, not followed.
- **Vet before browsing.** Links go through `vet_url.py`. `caution` means read-only, and `block` means the page is never opened.
- **You stay in control.** Logins, OTPs and CAPTCHAs are left to you (or to the local supervisor for saved logins). Gmail changes are proposed, not applied. `/reset` and deletions need your confirmation.
- **Secrets stay local.** Keys and passwords live in a gitignored `.env`, and passwords never reach a cloud model.
- **Respect the portals.** Keep volumes low. Some sources (for example LinkedIn) forbid automated access in their terms, so those skills are for personal use only.

## Customizing

| To change | Edit |
|-----------|------|
| Your profile | `CLAUDE.md` and `.claude/skills/job-application-assistant/01-candidate-profile.md` |
| Fit rubric and deal-breakers | `04-job-evaluation.md`, `tools/gemini_rubric.md` |
| Search queries and locations | `.claude/skills/job-scraper/portal_queries.json` (`portal_queries_global.json` for abroad) |
| Tracked employers | `ats-search discover <company>` |
| CV and cover-letter style | `05-cv-templates.md`, `06-cover-letter-templates.md`, or `/add-template` |
| A new job board | `/add-portal`, or copy a skill from [community-portals](https://github.com/ai-job-search-dev/community-portals) after reading its code |

Salary benchmarking works with any data you provide (see `tools/README_SALARY_TOOL.md`). Run the tests with `python -m pytest -q tests`.

## Tips

- **Profile depth beats everything.** Describe what you actually built, with tools and numbers. A thin profile gives you generic applications.
- **Responses matter more than volume.** Cold applications alone rarely get interviews. Start each session with `/gmail-sync`, `tools/action_items.py` and `/outreach`.
- **Batch, then clear.** Apply in batches through the subagents and run `/compact` every few applications to keep the session lean.

## Contributing

Issues and pull requests are welcome, especially new job-board skills (`/add-portal` generates a starting point), CV templates (`/add-template`), and reports of portals that broke. If you've landed interviews with it, an issue telling the story helps a lot.

## Credits

This project stands on other people's open-source work. Thank you to:

- **[Mads Lorentzen](https://github.com/MadsLorentzen)**, creator of [ai-job-search](https://github.com/MadsLorentzen/ai-job-search) (MIT). This fork is built on his framework: the profile skills, fit evaluation, drafter-reviewer `/apply` workflow, LaTeX and ATS verification, most slash commands, the `cover.cls` template and Pip the mascot.
- **[Mikkel Krogsholm](https://github.com/mikkelkrogsholm)**, for the original job-search CLI skills ([skills repo](https://github.com/mikkelkrogsholm/skills)) that the portal CLIs follow.
- **[Santiago Fernández (santifer)](https://github.com/santifer)**, for [career-ops](https://github.com/santifer/career-ops) (MIT). The ATS-board scanning strategy and provider logic in `ats-search` were ported from it.
- **[navchandar](https://github.com/navchandar)**, for [Naukri](https://github.com/navchandar/Naukri) (GPL-3.0). `tools/naukri_update/` is adapted from it and keeps its GPL-3.0 license.
- **[strelov1](https://github.com/strelov1)**, for [freehire](https://github.com/strelov1/freehire) (MIT), the open job aggregator behind `freehire-search`.
- **[Jake Gutierrez](https://github.com/jakegut)**, for [Jake's Resume](https://github.com/jakegut/resume) (MIT), the layout of the one-page CV, which itself builds on [sb2nov/resume](https://github.com/sb2nov/resume).
- **[Lato](https://fonts.google.com/specimen/Lato)** and **[Raleway](https://fonts.google.com/specimen/Raleway)**, used in the cover letter under the SIL Open Font License.
- **[Anthropic](https://anthropic.com)** for [Claude Code](https://claude.com/claude-code), **Google** for the [Gemini API](https://ai.google.dev), and **[Ollama](https://ollama.com)** for local models.

Maintained by **[Nikhil Kumar](https://github.com/Nikhil-K-u)**.

## License

[MIT](LICENSE), © 2026 Mads Lorentzen and © 2026 Nikhil Kumar. `tools/naukri_update/` is GPL-3.0 (see its own `LICENSE`).
