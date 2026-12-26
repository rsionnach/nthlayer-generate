#!/usr/bin/env bash
# Golden Principle #6, no orphaned to-dos: each marker comment names a bead,
# TODO(opensrm-xxxx) or TODO(bd-xxxx). The check is check_no_orphan_todos.py.
set -euo pipefail
exec python3 "$(dirname "${BASH_SOURCE[0]}")/check_no_orphan_todos.py" "${1:-.}"
