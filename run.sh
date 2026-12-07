#!/usr/bin/env bash
cd "$(dirname "$0")"
if [ $# -eq 0 ]; then
  python3 mgd_auto.py users
  echo
  echo "usage: ./run.sh [users|login|state|auto|in|out|daemon|paper]"
  echo "e.g.:   ./run.sh auto --dry"
else
  python3 mgd_auto.py "$@"
fi
