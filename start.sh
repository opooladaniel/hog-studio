#!/bin/sh
# Runs Hog Studio from its source code on Linux or Mac. The first start downloads what it needs (about 500 MB).
cd "$(dirname "$0")" || exit 1
PATH="$HOME/.local/bin:$PATH"
if ! command -v uv >/dev/null 2>&1; then
  echo "Installing uv, the free tool that sets up Python..."
  curl -LsSf https://astral.sh/uv/install.sh | sh || exit 1
fi
exec uv run --no-dev hogstudio "$@"
