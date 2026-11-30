#!/usr/bin/env bash
set -euo pipefail

usage() {
    echo "Usage: bash run-experiments.sh [all|granite|gemma] [--port PORT] [--server PATH] [--output-root DIR]"
}

case "${1:-all}" in
    all) models=(granite gemma) ;;
    granite|gemma) models=("$1") ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; exit 2 ;;
esac
if (( $# )); then shift; fi

launcher="$(dirname -- "${BASH_SOURCE[0]}")/run-local-model.py"
python_bin="${PYTHON:-python3}"
if [[ -z "${PYTHON:-}" ]] && ! command -v python3 >/dev/null; then
    python_bin=python
fi
for model in "${models[@]}"; do
    "$python_bin" "$launcher" "$model" "$@" --suites formal
done
