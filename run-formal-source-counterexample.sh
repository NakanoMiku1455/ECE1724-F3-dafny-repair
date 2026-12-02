#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
python_bin="${PYTHON:-python}"
if [[ -z "${PYTHON:-}" ]]; then
    if [[ -n "${WSL_DISTRO_NAME:-}" && -z "${DAFNY_PATH:-}" && -x .venv/Scripts/python.exe && -f .tools/dafny-4.11.0/dafny/Dafny.exe ]]; then
        python_bin=./.venv/Scripts/python.exe
    elif ! command -v python >/dev/null; then
        python_bin=python3
    fi
fi
exec "$python_bin" -u rerun_formal.py source-and-dafny "$@"
