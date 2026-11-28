#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

python -m compileall -q organwind
python -m organwind design examples/chapel.json -o results/chapel-report.json
python -m organwind verify results/chapel-report.json
python -m organwind demo
