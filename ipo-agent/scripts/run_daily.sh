#!/usr/bin/env bash
set -euo pipefail

cd "$HOME/ws/agents/ipo-agent"
source "$HOME/.pyenv/versions/3.10.6/bin/python" -m ipo_scout.main --run-once >> "data/run_$(date +\%Y\%m\%d).log" 2>&1
