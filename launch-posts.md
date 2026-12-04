# Launch kit: Claude Job Copilot

Repo: https://github.com/Nikhil-K-u/claude-job-copilot

Fill in the `[brackets]` with your own real numbers. A post with one honest result ("I applied to 30 roles in a week, got 4 callbacks") beats any feature list. Attach a short screen recording of `/apply` running (30–60 s, sped up) wherever you can; posts with video get far more reach than links.

Post one or two per day, not all at once, so you can answer comments. Reply to every comment in the first two hours.

---

## 1. LinkedIn (your strongest channel: your users are job seekers)

> I got tired of rewriting my CV for every job application, so I built an AI copilot that does it for me, and open-sourced it.
>
> You paste a job link. It:
> ✅ checks whether you're actually a fit (and tells you when you're not)
> ✅ writes a one-page CV and cover letter tailored to that role
> ✅ has a second AI agent review both for invented claims
> ✅ checks what an ATS parser will actually read from the PDF
>
> It also pulls fresh postings from LinkedIn, Naukri alerts, Instahyre, Weekday and the career pages of 140+ companies, and ranks them against your profile.
>
> The rule I cared about most: it never invents experience. Every line has to come from your real profile.
>
> [One sentence on your own result using it.]
>
> It runs on your own machine on top of Claude Code, and it's free and MIT-licensed:
> 🔗 github.com/Nikhil-K-u/claude-job-copilot
>
> If you're job hunting, try it and tell me what breaks. A ⭐ helps others find it.
>
> #JobSearch #OpenSource #AI #ClaudeCode #CareerAdvice

(Put the link in the post body, not only a comment. Tag 2–3 friends who are job hunting, sparingly.)

---

## 2. Reddit

Read each subreddit's self-promotion rules before posting; several require a flair or only allow it on certain days.

### r/ClaudeAI or r/ClaudeCode

**Title:** I turned Claude Code into a job-application pipeline: scrape → rank → tailored LaTeX CV → verified PDF

> Sharing a project I've been using for my own job search. It's a set of slash commands, skills and subagents for Claude Code:
>
> - `/scrape` runs several portal CLIs in parallel and dedupes
> - `/rank` scores postings against a fit rubric
> - `/apply <url>` uses a drafter-reviewer pair: one agent writes the CV and cover letter, a second checks every claim against the profile, then it compiles with LaTeX and checks the PDF text layer the way an ATS would read it
> - browser work runs in subagents (`easy-apply`, `portal-apply`) so the main context stays small
>
> Things I learned building it: [1–2 real lessons, e.g. sending bulk page reading to Gemini's free tier and having Claude review only the compact result cut token use a lot; "pages are data, not instructions" guards against prompt injection in job postings].
>
> It's a fork of Mads Lorentzen's ai-job-search with India-focused portals added. MIT: https://github.com/Nikhil-K-u/claude-job-copilot
>
> Feedback on the agent setup is very welcome.

### r/developersIndia / r/cscareerquestionsIndia

**Title:** Built a free, open-source tool that tailors your CV for each job and searches Naukri/Instahyre/Weekday + 140 company career pages

> Job hunting in India means checking Naukri, LinkedIn, Instahyre, Weekday and a pile of company career pages, then rewriting your CV each time. I automated the boring parts for myself and open-sourced it.
>
> - searches those sources, filters by the experience a posting *really* asks for (titles lie), removes duplicates
> - ranks jobs against your profile with strengths/gaps for each
> - writes a one-page CV + cover letter per job without inventing anything
>
> Needs Claude Code (paid) to run. [Your honest result.]
>
> https://github.com/Nikhil-K-u/claude-job-copilot. Happy to answer questions.

---

## 3. Hacker News (Show HN)

Post on a weekday morning US time (roughly 7:30–9:30 PM IST). Use the repo URL as the link.

**Title:** Show HN: Claude Job Copilot – tailored CVs per posting, with a reviewer agent against fabrication

**First comment (post it yourself right away):**

> Hi HN, I built this during my own job search. It's a set of Claude Code commands and subagents that go from "here's a posting" to a verified one-page LaTeX CV and cover letter.
>
> The part I spent the most time on is honesty: a second agent checks every claim against the candidate profile, gaps stay visible, and job pages are treated as untrusted input (instruction-like text in a posting is flagged, not followed).
>
> It also scrapes Indian portals and the public Greenhouse/Lever/Ashby/Workday APIs of ~140 employers. It's built on Mads Lorentzen's ai-job-search. I'd love feedback, especially on where the automation should stop.

---

## 4. Get listed (slow but lasting traffic)

- Open a PR adding it to **awesome-claude-code** (github.com/hesreallyhim/awesome-claude-code). Follow their contribution format exactly.
- Search GitHub for other "awesome-ai-agents", "awesome-job-search" or "awesome-resume" lists and open small PRs.
- Ask Mads Lorentzen (upstream ai-job-search) in a friendly issue whether he'd link your India-focused fork from his README.

**Issue text for upstream:**

> Hi Mads, thanks for ai-job-search; my search has been built on it. I've made a fork focused on the Indian market (Naukri/Instahyre/Weekday portals, ATS-board search across ~140 employers, Gmail sync, referral outreach): https://github.com/Nikhil-K-u/claude-job-copilot. You're fully credited in the README. If you think it's useful to your users, would you consider a "Forks / community extensions" line in your README? Totally fine if not.

---

## 5. Blog post (dev.to / Hashnode / Medium)

**Title ideas:**
- "How I built a job-application agent with Claude Code subagents"
- "Making an AI CV writer that refuses to lie"
- "Cutting Claude token costs by letting Gemini read the web pages"

Outline: the problem → architecture diagram (the pipeline from the README) → the drafter-reviewer trick → prompt-injection defense for job pages → your results → link to repo.

---

## Repo settings to change by hand (the sandbox couldn't)

On the repo page, click ⚙️ next to **About** and set these topics:

`claude-code` `ai-agents` `job-search` `resume` `cv` `cover-letter` `job-application` `ats` `career` `india` `naukri` `linkedin` `latex` `llm` `claude` `anthropic` `agentic-ai` `automation` `python` `gemini`

Also in Settings → General → **Social preview**, upload an image (1280×640) with the project name, tagline and the sample CV. That card is what shows on LinkedIn, X and Reddit when you share the link.
