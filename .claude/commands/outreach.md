# /outreach - Send referral connection notes for recent applications

Argument (optional): `N` = number of companies (default 6), or a company name to do just that one.

Cron can't drive Chrome, so this runs at the start of a session (see the response-loop-first memory). Run it on weekday mornings; that's when people reply most.

## Step 1 - Build the batch
1. `python3 tools/outreach/outreach.py plan --max <N>`. It writes `tools/outreach/queue.json` from tracker rows that are `applied`, from the last 10 days, and have no `contact_person`. Companies already contacted are left out, and companies with hand-written notes come first.
2. If `quota.today_left` is 0 or `blocked` is true, say so and stop. Stopping protects your LinkedIn account. The caps are 12 a day and 80 a week.
3. People per company = min(2, today_left ÷ companies, at least 1).

## Step 2 - One approval for the whole batch
Show the user a single table: company, role, the note (render it with a placeholder name such as "Priya" so they can read it), and the number of people. Ask once: "Send all?". They can drop companies. After that yes, send everything without asking again (do-more-less-handoff memory).

## Step 3 - Send
For each company in turn (never in parallel, because it's one LinkedIn session), launch the `linkedin-outreach` agent with: the company, "new tab" for the first company and then the same tab, the number of people, and the queue entry JSON. Pass on any `LIMIT` and stop the whole batch at once.

## Step 4 - Report
- List every line the agents returned. The agent has already logged each send to `tools/outreach/sent_log.jsonl` and to the tracker's `contact_person` and notes.
- Remind the user of the follow-up message to send after someone accepts: it includes the job link and the CV.

## Email (recruiters only)
Email only addresses we actually have: a recruiter's address from a Gmail thread (/gmail-sync) or printed in the posting. Never guess `first.last@company`. Create a **Gmail draft** with the Gmail connector (subject: "Application: <role> - [YOUR_NAME]", a 4-line body using the same pitch, CV PDF noted), then tell the user the drafts are ready to send. Drafts, not direct sends, so the user can review them and pick the right "From" address.

## Note budget and no-note mode (learned 2026-11-28)
- LinkedIn caps invite notes at **200 chars** and allows only about **3 personalized invites a month**, even with Premium. `render` enforces the 200-char limit; `--alum` adds a fellow-alum line.
- Once the month's notes are used up, the user's standing instruction (2026-11-28) is: **send plain connection requests (no note) to 1 person at every applied company**. Run `plan --days 400 --max 500`, then give one `linkedin-outreach` agent up to 6 companies in `mode=no-note`. The 12/day and 80/week caps still apply, so the list is worked through over several days, newest applications first.
- Invites without a note need a follow-up once accepted: a normal message to the new 1st-degree connection (no monthly limit) with the referral ask, the job link and the CV.
