#!/usr/bin/env sh
set -eu

SCRIPT_PATH="$0"
if command -v readlink >/dev/null 2>&1; then
    HOPS=0
    while [ -L "$SCRIPT_PATH" ] && [ "$HOPS" -lt 40 ]; do
        LINK_DIR="$(CDPATH= cd -- "$(dirname -- "$SCRIPT_PATH")" && pwd)"
        LINK_TARGET="$(readlink "$SCRIPT_PATH")" || break
        case "$LINK_TARGET" in
            /*) SCRIPT_PATH="$LINK_TARGET" ;;
            *)  SCRIPT_PATH="$LINK_DIR/$LINK_TARGET" ;;
        esac
        HOPS=$((HOPS + 1))
    done
fi
SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$SCRIPT_PATH")" && pwd -P)"

for py in python3 python; do
    if command -v "$py" >/dev/null 2>&1 && "$py" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >/dev/null 2>&1; then
        exec "$py" "$SCRIPT_DIR/start.py" "$@"
    fi
done

printf '%s\n' "[reuse-before-build] Python 3.10+ (python3 or python) was not found on PATH." >&2
exit 1
