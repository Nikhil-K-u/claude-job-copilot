#!/bin/zsh
# Daily Naukri profile refresh, run by launchd (see README.md)
cd "$(dirname "$0")" || exit 1
echo "=== $(date "+%F %T")" >> runs.log
../../.venv/bin/python naukri.py >> runs.log 2>&1
