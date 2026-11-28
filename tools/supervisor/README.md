# Supervisor Local Running LLM

An on-device supervisory agent for the AI Job Search workflow. It automatically detects authentication/login screens on employer and ATS portals (Workday, Oracle, iCIMS, SmartRecruiters, Microsoft Careers, LinkedIn, etc.), extracts matching credentials from your `.env` file, fills the ID and password in your place, submits the sign-in form, and automatically resumes Claude's work.

---

## Why This Exists

During automated job applications (via `/apply`, `portal-apply`, or `easy-apply`), portals often require candidate account authentication (e.g., Workday login, Microsoft Careers account, Oracle sign-in).

Previously, Claude had to stop and wait:
`paused at sign-in (the user to sign in)` or return `NEEDS_INPUT`.

With the **Supervisor Local Running LLM**:
1. The supervisor detects the login screen or credential prompt.
2. It uses local reasoning (Ollama running `qwen3.5:9b`, or the instant rule classifier fallback) to map the username/email and password fields and submit button.
3. Credentials are pulled safely from `.env` — **passwords are kept strictly on localhost and never sent to cloud LLMs**.
4. The supervisor types your ID and password, clicks Sign In, and signals Claude to continue.
5. Claude immediately resumes its job without manual babysitting.

---

## Architecture

```
                    ┌──────────────────────────────────────────────┐
                    │               Claude Code                    │
                    │   (/apply, portal-apply, easy-apply)         │
                    └──────────────┬───────────────────────────────┘
                                   │
              Encounters Login Wall / Password / Sign-In
                                   │
       ┌───────────────────────────┴───────────────────────────┐
       ▼                                                       ▼
[Mode 1: Browser-Native]                              [Mode 2: PTY Supervisor]
Claude calls:                                         Runs: `tools/supervisor/cld`
`await __supervisorLogin();`                           Watches Claude's terminal output.
       │                                                       │
       └───────────────────────────┬───────────────────────────┘
                                   ▼
       ┌───────────────────────────────────────────────────────────────┐
       │                 Supervisor Local LLM Engine                   │
       │                                                               │
       │  1. Local LLM (Ollama / Qwen3.5) or LocalRuleClassifier       │
       │     -> Identifies portal, user CID, pass CID, submit CID      │
       │                                                               │
       │  2. Credential Vault                                          │
       │     -> Securely reads ID & password for portal from `.env`   │
       │                                                               │
       │  3. Page Digest Server (`/supervisor/login`) / Browser Bridge │
       │     -> Dispatches inputs & triggers Sign In                   │
       └───────────────────────────┬───────────────────────────────────┘
                                   │
                 Sign-in completed & page transitions
                                   │
                                   ▼
                    Claude resumes work automatically!
```

---

## Setup & Configuration

### 1. Configure Credentials in `.env`

Add your default portal credentials (or specific portal overrides) to your `.env` (or parent directory `../.env`):

```bash
# Default credentials used for ATS portals
PORTAL_DEFAULT_EMAIL=you@example.com
PORTAL_DEFAULT_PASSWORD=YourSecurePasswordHere!

# Specific overrides (optional)
WORKDAY_PASSWORD=YourWorkdayPassword!
MICROSOFT_PASSWORD=YourMicrosoftPassword!
ORACLE_PASSWORD=YourOraclePassword!
ICIMS_PASSWORD=YourIcimsPassword!
SMARTRECRUITERS_PASSWORD=YourSmartRecruitersPassword!
LINKEDIN_PASSWORD=YourLinkedInPassword!
NAUKRI_PASSWORD=YourNaukriPassword!
```

### 2. (Optional) Run Local LLM with Ollama

The supervisor connects to a local LLM via Ollama (`http://localhost:11434`):

```bash
# Pull the recommended model (lightweight, runs fast on Mac M-series)
ollama pull qwen3.5:9b
```

> **Note:** If Ollama is offline or not installed, the supervisor automatically uses its built-in `LocalRuleClassifier`. You never have to worry about the supervisor failing or hanging.

---

## How to Use

### Method 1: Run Claude under the Supervisor (Interactive PTY Wrapper)

Run Claude wrapped in the supervisor:

```bash
./tools/supervisor/cld
```

or:

```bash
python3 tools/supervisor/supervisor.py run claude
```

The supervisor launches Claude in a pseudo-terminal session. Whenever Claude encounters a login wall or prints `NEEDS_INPUT` for credentials, the supervisor automatically fills the credentials into Chrome and sends a resume signal into Claude's terminal.

### Method 2: Browser-Native in Claude Agent (`portal-apply` / `easy-apply`)

When Claude is running `portal-apply` or `easy-apply` directly in Chrome, it executes:

```javascript
await __supervisorLogin();
```

The local supervisor engine immediately fills the ID & password from `.env` and clicks Sign In. Claude then continues to the next step.

### Method 3: One-Shot Fill on Active Browser Tab

If you are already on a login page in Google Chrome and want the supervisor to type your credentials and submit:

```bash
python3 tools/supervisor/supervisor.py fill-active
```

---

## CLI Utilities

```bash
# Check status of Local LLM, configured credentials (masked), and server
python3 tools/supervisor/supervisor.py status

# Run diagnostic self-tests
python3 tools/supervisor/supervisor.py test

# Trigger immediate login on active Chrome tab
python3 tools/supervisor/supervisor.py fill-active

# Run any command under PTY supervision
python3 tools/supervisor/supervisor.py run claude
```

