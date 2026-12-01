#!/usr/bin/env bash
# Shim: the nightly Postgres backup moved to ops/backup_postgres.sh (restructure P5).
#
# Shim until the owner edits the 03:10 crontab line; removed in P11.
# Cron still runs this path (`sg docker -c 'BACKUP_TRIGGER=cron <repo>/scripts/backup_postgres.sh'`).
# exec keeps the environment, the arguments, the exit status and the redirections,
# and hands the real script its own absolute path as $0, so its
# `cd "$(dirname "$0")/.."` lands on the repo root.
set -euo pipefail
exec "$(cd "$(dirname "$0")/.." && pwd)/ops/backup_postgres.sh" "$@"
