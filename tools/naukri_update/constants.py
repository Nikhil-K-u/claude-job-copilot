# Configuration and constants used in the script.
# Local change (2026-10-19): credentials come from tools/naukri_update/.env (chmod 600),
# which you fill in yourself; nothing secret lives in this file.
import os
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_REPO = _HERE.parent.parent


def _load_env(path):
    env = {}
    if path.exists():
        for line in path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    return env


# The bot's own .env wins; empty values there fall back to the project .env
_ENV = {k: v for k, v in _load_env(_REPO / ".env").items() if v}
_ENV.update({k: v for k, v in _load_env(_HERE / ".env").items() if v})

USERNAME = _ENV.get("NAUKRI_USERNAME", "")
PASSWORD = _ENV.get("NAUKRI_PASSWORD", "")
MOBILE = _ENV.get("NAUKRI_MOBILE", "+00 0000000000")
# The 1-page base CV, uploaded unmodified (updatePDF stays False in naukri.py)
ORIGINAL_RESUME_PATH = str(_REPO / "cv" / "main_onepage.pdf")
MODIFIED_RESUME_PATH = str(_HERE / "modified_resume.pdf")
NAUKRI_LOGIN_URL = "https://www.naukri.com/nlogin/login"
NAUKRI_PROFILE_URL = "https://www.naukri.com/mnjuser/profile"
