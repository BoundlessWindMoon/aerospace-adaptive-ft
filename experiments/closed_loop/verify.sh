#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
for dir in results/closed_loop/pilot results/closed_loop results/closed_loop/predicated
do
    python3 -B experiments/closed_loop/audit.py --out "$dir"
done
python3 -B experiments/closed_loop/compare.py --audit
python3 -B experiments/closed_loop/mixture.py
