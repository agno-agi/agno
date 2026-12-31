#!/usr/bin/env bash
# Refresh the Python 3.12 lock from the local framework and the Learning extras.
set -euo pipefail

cd "$(dirname "$0")/../.."
export UV_CUSTOM_COMPILE_COMMAND="./cookbook/15_learning/generate_requirements.sh"
uv pip compile cookbook/15_learning/requirements.in \
    --python-version 3.12 --upgrade \
    --output-file cookbook/15_learning/requirements.txt
