#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")"
UV_CUSTOM_COMPILE_COMMAND="./generate_requirements.sh" \
    uv pip compile requirements.in --python-version 3.12 --upgrade "$@" -o requirements.txt
