#!/usr/bin/env bash
# Golden Principle #3, structured logging only: no bare print() outside a
# command's own output. The check is check_no_unstructured_logging.py.
set -euo pipefail
exec python3 "$(dirname "${BASH_SOURCE[0]}")/check_no_unstructured_logging.py" "${1:-.}"
