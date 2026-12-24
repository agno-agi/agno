#!/bin/bash

############################################################################
# Generate requirements.txt from requirements.in
############################################################################

set -eu

echo "Generating requirements.txt"

CURR_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

cd "$CURR_DIR"
UV_CUSTOM_COMPILE_COMMAND="./generate_requirements.sh" \
  uv pip compile --python 3.12 requirements.in --upgrade -o requirements.txt
