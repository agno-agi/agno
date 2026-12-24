#!/usr/bin/env bash
# Create or update just the Learning environment without replacing an existing one.
set -euo pipefail

cd "$(dirname "$0")/../.."
python_bin=".venvs/learning/bin/python"
if ! command -v uv >/dev/null; then
    echo "Install uv before running this script." >&2
    exit 1
fi
if [[ ! -x "$python_bin" ]]; then
    uv venv .venvs/learning --python 3.12
fi
uv pip install --python "$python_bin" -r cookbook/15_learning/requirements.txt

echo "Run from the repository root after setting OPENAI_API_KEY"
echo "$python_bin cookbook/15_learning/00_quickstart/01_always_learn.py"
