#!/bin/sh
set -eu
directory=$(CDPATH='' cd -P "$(dirname "$0")" && pwd)
exec "${DIGITAL_LIFE_PYTHON:-python3.12}" "$directory/launcher.py" "$@"
