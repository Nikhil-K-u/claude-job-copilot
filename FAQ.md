# Claude Job Copilot — AI job search and application assistant

> An open-source, local-first job-search copilot built on Claude Code. Discover and rank job postings, tailor LaTeX CVs and cover letters, prepare for interviews, and assist with application forms while keeping your profile and credentials on your own machine.

Claude Job Copilot is a self-hosted workflow for job seekers who want practical AI assistance across the application process—not a hosted job board or a promise of automated hiring outcomes. It combines Claude Code, Python tools, TypeScript/Bun job-search CLIs, optional Gemini integrations, and LaTeX document templates.

## What it helps you do

- **Search for jobs:** query supported job portals, public employer ATS boards, and configured job-alert sources; deduplicate and enrich results.
- **Evaluate fit:** compare postings with your skills, experience, preferences, and constraints, then produce a ranked shortlist with strengths and gaps.
- **Tailor application documents:** create role-specific CVs and cover letters from your profile, with reviewer feedback and PDF/text checks.
- **Prepare and follow up:** build interview preparation notes, track outcomes, and assist with referral outreach and application follow-up.
- **Assist with forms:** use browser workflows for supported application forms, with user oversight and safety checks.

The main workflow is `/setup` → `/scrape` → `/rank` → `/apply` → `/interview` and `/outcome`. See the [README](README.md) for the full command list and [SETUP.md](SETUP.md) for installation instructions.

## Who it is for

Job seekers comfortable using a local command-line workflow who want to adapt an AI-assisted job-search process to their own profile, target roles, locations, and document templates. The project includes India/global sources alongside Danish portal examples; availability and behavior vary by portal and may change over time.

## Technology and requirements

- [Claude Code](https://claude.com/claude-code) and an eligible Claude plan or Anthropic API credits
- Python 3.10+ and [Bun](https://bun.sh) for the job-search CLIs
- LaTeX (`lualatex` and `xelatex`) to compile the supplied CV and cover-letter templates
- Optional Gemini API key for supported reading and ranking tasks; optional Chrome/browser setup for browser-assisted applications

This is a local repository workflow, not a hosted web application. Some features require separate accounts, API credentials, browser extensions, or portal access. See [SETUP.md](SETUP.md) before installing.

## Privacy, safety, and limitations

Personal profile and application data are added by the user during `/setup`; they are not shipped as a populated profile. Keep personalized files and credentials in a private local copy or private repository. A fork of this public repository is public.

The project aims to keep credentials local, vet URLs before browser access, treat job-posting pages as untrusted data, and require user involvement for sensitive steps. Job-site access is subject to each site's terms and technical restrictions. Review those terms and use the tools responsibly. AI-generated documents must be checked for accuracy; the workflow is designed not to invent qualifications, but the user remains responsible for every submitted claim.

## Frequently asked questions

### What is Claude Job Copilot?

It is an open-source AI job-search assistant built on Claude Code. It helps search and rank job postings, assess fit, tailor CVs and cover letters, prepare for interviews, and manage parts of the application workflow from a local repository.

### Does it automatically apply to every job?

No. It offers browser-assisted form-filling for supported workflows, but availability varies by site. Users stay involved in login, verification, and other sensitive steps, and should review every answer before submission. Respect the terms of each job portal.

### Does it work outside India or Denmark?

The repository includes India/global search sources and Danish portal examples. For other regions, users can configure searches and use `/add-portal` to scaffold a job-board skill. Portal coverage is not universal and depends on the source's availability and access rules.

### Does it generate an ATS-friendly resume?

It can tailor LaTeX CVs and run PDF text-layer checks intended to catch extraction and keyword-coverage issues. These checks do not guarantee compatibility with every applicant tracking system or a successful application.

### Is it a hosted service? Where does my data go?

No; it is a local command-line project, not a hosted SaaS product. Profile data is provided by the user. Optional AI features may send task content to the configured provider, so review provider settings and data policies before use. Keep API keys in the gitignored `.env` file and do not push personal application data to a public fork.

### What do I need to get started?

Claude Code, Python 3.10+, Bun for portal CLIs, and a LaTeX distribution for compiling documents. Gemini and browser integrations are optional. Follow [SETUP.md](SETUP.md) for the full platform-specific steps.

### Is this affiliated with Anthropic or job portals?

No. It is an independent community project and is not affiliated with or endorsed by Anthropic, Google, or any job portal.

## Project links

- [Repository and feature overview](README.md)
- [Installation and setup guide](SETUP.md)
- [License](LICENSE)
- [Maintainer](https://github.com/Nikhil-K-u)
