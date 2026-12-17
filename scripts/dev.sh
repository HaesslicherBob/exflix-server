#!/usr/bin/env bash
# Lokaler Entwicklungsserver. Die Zugangsdaten kommen per SSH aus CT 106 und
# bleiben nur im Speicher dieses Prozesses; es wird keine .env geschrieben.
set -euo pipefail
cd "$(dirname "$0")/.."
set -a
# shellcheck disable=SC1090
source <(ssh -o BatchMode=yes pve 'pct exec 106 -- cat /opt/jellyfin-netflix/.env')
set +a
exec .venv/bin/uvicorn --factory recommender.main:app --host 127.0.0.1 --port "${PORT:-8090}" "$@"
