#!/usr/bin/env bash
# RankRelay 全量回归：既有/新增 unittest + 真实子进程与 HTTP 端到端交割脚本。
set -euo pipefail
cd "$(dirname "$0")/.."

export PYTHONPATH=src
export PYTHONDONTWRITEBYTECODE=1

echo "== unittest discover =="
python3 -m unittest discover -s tests -v

echo
echo "== scripts/regression_delivery.py (CLI 子进程 + HTTP) =="
python3 scripts/regression_delivery.py
