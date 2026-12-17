#!/usr/bin/env bash
# Baut den Bibliotheks-Index neu (aus jellyfin.db in CT 103) und deployt ihn
# nach CT 106 (Recommender-Container). Taeglich per Cron.
set -euo pipefail

PROJECT=/home/hermes/projects/jellyfin-netflix
LOG=/home/hermes/logs/jfn-rebuild.log
SSH_OPTS="-o BatchMode=yes -o IdentitiesOnly=yes -o ClearAllForwardings=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=15"
HOST=root@192.168.1.9

mkdir -p /home/hermes/logs
exec >>"$LOG" 2>&1

echo "[$(date -Is)] Index-Rebuild gestartet"

TMP=$(mktemp /tmp/jfn_index.XXXXXX.json)
trap 'rm -f "$TMP"' EXIT

# 1) Index aus jellyfin.db bauen (laeuft im Jellyfin-CT 103, hat DB-Zugriff)
ssh $SSH_OPTS "$HOST" 'pct exec 103 -- python3 -' < "$PROJECT/recommender/db_index.py" > "$TMP"

# 2) Validieren (muss >1000 Items haben, sonst Abbruch ohne Deploy)
N=$(python3 -c "import json; d=json.load(open('$TMP')); print(len(d.get('items', [])))")
if [ "$N" -lt 1000 ]; then
    echo "FEHLER: Index hat nur $N Items, Deploy abgebrochen."
    exit 1
fi
echo "Index gebaut: $N Items"

# 3) Nach CT 106 bringen
scp $SSH_OPTS "$TMP" "$HOST:/tmp/jfn_index_new.json"
ssh $SSH_OPTS "$HOST" 'pct push 106 /tmp/jfn_index_new.json /tmp/jfn_index_new.json'

# 4) Aktivieren + Container neu laden
ssh $SSH_OPTS "$HOST" 'pct exec 106 -- bash -c "mv /tmp/jfn_index_new.json /opt/jellyfin-netflix/data/index_raw.json && docker restart jellyfin-netflix"'

echo "[$(date -Is)] Fertig: Index ($N Items) deployed, Container neu gestartet."
