#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
umask 077
if [[ -x ./relay-pbx ]]; then
    exec ./relay-pbx "$@"
fi
python_bin="${PYTHON:-python3}"
"$python_bin" -c 'import sys; assert (3,12)<=sys.version_info[:2]<=(3,13), "Use Python 3.12 or 3.13, or run the packaged Linux build."'
if [[ ! -x .venv/bin/python ]]; then "$python_bin" -m venv .venv; fi
if ! cmp -s requirements.lock .venv/relay.lock; then
    .venv/bin/python -m pip install --only-binary=:all: -r requirements.lock
    cp requirements.lock .venv/relay.lock
fi
exec .venv/bin/python main.py "$@"
