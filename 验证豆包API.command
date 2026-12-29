#!/bin/sh
set -eu
cd "$(dirname "$0")"
unset PYTHONHOME PYTHONPATH
export PYTHONNOUSERSITE=1
py=python3
if [ -x .venv/bin/python ]; then py=.venv/bin/python; fi
exec "$py" -BsE doubao_probe.py "$@"
