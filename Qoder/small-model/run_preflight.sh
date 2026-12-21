#!/usr/bin/env bash
set -euo pipefail
export NO_PROXY="localhost,127.0.0.1"
export no_proxy="localhost,127.0.0.1"
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="D:/rsi"
cd /d/rsi
"/d/rsi/.venv/Scripts/python.exe" -B -u train.py --config D:/rsi/config.json --preflight --run-id preflight-001
