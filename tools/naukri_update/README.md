# Naukri daily profile refresh

Adapted on 2026-10-19 from [navchandar/Naukri](https://github.com/navchandar/Naukri) (GPL-3.0, see LICENSE).
Naukri recruiters sort by "recently updated", so once a day this logs in, re-saves the profile (re-enters the
same mobile number) and re-uploads `cv/main_onepage.pdf`. It does nothing else: no applying, no edits to the
headline or summary.

## Local changes vs upstream
- `constants.py` reads `NAUKRI_USERNAME` / `NAUKRI_PASSWORD` / `NAUKRI_MOBILE` from `tools/naukri_update/.env`,
  so no credential sits in code. The resume path points at the 1-page base CV.
- `updatePDF = False`: the CV is uploaded unmodified. Upstream can stamp random hidden text onto the PDF, which
  could confuse ATS parsers.
- The upload date check uses `%-d` on macOS (upstream's `%#d` is Windows-only).
- `main()` stops early if credentials are missing.
- Dropped upstream's `test.py`, which overwrites the resume path with a blank PDF, and its CI workflow.

## Setup
Installed 2026-10-19:
- `.env` (chmod 600) holds `NAUKRI_USERNAME`. **Add `NAUKRI_PASSWORD=` yourself.**
- `run.sh` runs `naukri.py` and appends its output to `runs.log`.
- `~/Library/LaunchAgents/com.user.naukri-update.plist` runs `run.sh` daily at 09:30 (loaded).

First run by hand, with Chrome visible, to clear any OTP: `./run.sh`
Stop the schedule: `launchctl unload ~/Library/LaunchAgents/com.user.naukri-update.plist`

## Checking it
`naukri.log` should show "Naukri Login Successful", "Profile Update Successful" and "Resume Document Upload
Successful" each day. If the login fails, Naukri probably asked for an OTP: run it by hand once.
Keep it to once a day from home internet. Naukri's terms don't allow automation; the realistic risk is an OTP
challenge or a temporary lock.

After the CV changes, re-export `cv/main_onepage.pdf`; the next run uploads it automatically.
