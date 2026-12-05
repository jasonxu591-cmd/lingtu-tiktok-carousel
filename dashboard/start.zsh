#!/bin/zsh
set -eu
cd -- "${0:A:h:h}"
# Background services may not inherit Homebrew's PATH.
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin"
web="$PWD/dashboard/web"
state="$PWD/.dashboard"
py="$state/venv/bin/python"
mkdir -p "$state"
# Serialize dependency setup across simultaneous service starts.
zmodload zsh/system
touch "$state/setup.lock"
zsystem flock -f setup_fd "$state/setup.lock"

if [[ ! -x "$py" ]]; then
  echo "正在准备看板运行环境…"
  python3 -m venv "$state/venv"
fi
req_hash=$(shasum -a 256 dashboard/requirements.txt | cut -d ' ' -f 1)
if [[ ! -f "$state/python-deps" || "$(<"$state/python-deps")" != "$req_hash" ]]; then
  "$py" -m pip install --disable-pip-version-check -r dashboard/requirements.txt
  print -r -- "$req_hash" > "$state/python-deps"
fi

cd "$web"
lock_hash=$(shasum -a 256 package-lock.json | cut -d ' ' -f 1)
if [[ ! -x node_modules/.bin/vite || ! -f "$state/web-deps" || "$(<"$state/web-deps")" != "$lock_hash" ]]; then
  echo "正在准备前端依赖…"
  npm ci --no-audit --no-fund
  print -r -- "$lock_hash" > "$state/web-deps"
fi
zsystem flock -u "$setup_fd"
exec node dev.mjs "$@"
