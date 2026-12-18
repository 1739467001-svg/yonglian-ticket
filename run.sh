#!/bin/sh
set -eu
cd "$(dirname "$0")"
umask 077
test -f .env || sh setup.sh
set -a
. ./.env
set +a
export DEMO=0
if [ ! -x .venv/bin/python ]; then
  "${PYTHON:-python3.12}" -m venv .venv
fi
if [ ! -e .venv/.installed ] || [ requirements.txt -nt .venv/.installed ]; then
  if [ "$(uname -s)" = Linux ] && [ -f wheels/SHA256SUMS ] && .venv/bin/python -c 'import sys;sys.exit(sys.version_info[:2]!=(3,12))'; then
    (cd wheels && sha256sum -c SHA256SUMS)
    .venv/bin/python -m pip install --no-index --find-links=wheels -r requirements.txt
  else
    .venv/bin/python -m pip install -r requirements.txt
  fi
  touch .venv/.installed
fi
exec .venv/bin/gunicorn -b "${BIND_IP:-127.0.0.1}:${PORT:-8317}" --workers 2 --threads 3 --timeout 90 app:app
