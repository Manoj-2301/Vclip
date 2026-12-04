#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
echo "Make sure ffmpeg and ffprobe are installed and available on PATH."
python -m studio.server
