#!/bin/sh
set -eu
cd "$(dirname "$0")"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
export DEMO=1 DATA_DIR="$PWD/data/demo" PORT=8317
if curl -fsS "http://127.0.0.1:$PORT/api/session" 2>/dev/null | grep -q '"stages"'; then
  open "http://127.0.0.1:$PORT"
  exit 0
fi
if command -v uv >/dev/null; then
  if [ ! -x .venv-demo/bin/python ]; then uv venv --python 3.12 .venv-demo; fi
  uv pip install --python .venv-demo/bin/python -r requirements.txt
else
  if [ ! -x .venv-demo/bin/python ]; then python3.12 -m venv .venv-demo; fi
  .venv-demo/bin/python -m pip install -r requirements.txt
fi
printf '%s\n' '本机演示使用独立目录 data/demo，关闭本窗口会停止服务。'
(sleep 2; open "http://127.0.0.1:$PORT") &
exec .venv-demo/bin/python app.py
