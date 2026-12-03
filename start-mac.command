#!/bin/sh
cd "$(dirname "$0")" || exit 1
exec python3.13 run_web.py "$@"
