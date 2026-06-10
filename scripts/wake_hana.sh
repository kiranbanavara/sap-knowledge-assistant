#!/usr/bin/env bash
#
# wake_hana.sh — restart the free-tier HANA Cloud instance after its nightly
# auto-stop, refresh the IP allowlist to this machine's current public IP,
# and verify the database actually accepts connections.
#
# Usage:  ./scripts/wake_hana.sh
# Cron:   30 8 * * * /Users/kirankumar/Work/Learning/sap-knowledge-assistant/scripts/wake_hana.sh >> ~/wake_hana.log 2>&1
#
# Requires a valid cf CLI session. If the token has expired, log in again:
#   cf login -a https://api.cf.us10-001.hana.ondemand.com --sso-passcode <code>
#   (passcode from https://login.cf.us10-001.hana.ondemand.com/passcode)

set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SERVICE="sap-kb-hana"
MEMORY_GB=16          # required by the hana-free broker on every update
TIMEOUT_SECS=900      # instance start takes ~5-10 min
POLL_SECS=20

log() { printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*"; }

# 1. Confirm the cf session is still valid
if ! cf oauth-token >/dev/null 2>&1; then
    log "ERROR: cf session expired. Re-login with:"
    log "  cf login -a https://api.cf.us10-001.hana.ondemand.com --sso-passcode <code>"
    log "  (get a passcode at https://login.cf.us10-001.hana.ondemand.com/passcode)"
    exit 1
fi

# 2. Current public IP for the allowlist (skip allowlist update if lookup fails)
PUBLIC_IP="$(curl -s --max-time 10 https://api.ipify.org || true)"
if [[ "$PUBLIC_IP" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    PARAMS="{\"data\": {\"memory\": $MEMORY_GB, \"serviceStopped\": false, \"whitelistIPs\": [\"$PUBLIC_IP/32\"]}}"
    log "Waking $SERVICE (allowlisting $PUBLIC_IP/32)..."
else
    PARAMS="{\"data\": {\"memory\": $MEMORY_GB, \"serviceStopped\": false}}"
    log "Waking $SERVICE (could not determine public IP, leaving allowlist unchanged)..."
fi

# 3. Send the start request (idempotent if the instance is already running)
cf update-service "$SERVICE" -c "$PARAMS" >/dev/null

# 4. Poll until the broker reports success
elapsed=0
while true; do
    status="$(cf service "$SERVICE" | grep -m1 'status:' | sed 's/.*status: *//')"
    case "$status" in
        *succeeded*) log "Instance status: $status"; break ;;
        *failed*)    log "ERROR: $status"; cf service "$SERVICE" | grep -m1 'message:'; exit 1 ;;
    esac
    if (( elapsed >= TIMEOUT_SECS )); then
        log "ERROR: timed out after ${TIMEOUT_SECS}s (last status: $status)"
        exit 1
    fi
    sleep "$POLL_SECS"; elapsed=$((elapsed + POLL_SECS))
done

# 5. Prove the database is reachable with the credentials in .env
log "Testing database connection..."
"$REPO_DIR/venv/bin/python" - <<EOF
import os
from dotenv import load_dotenv
load_dotenv("$REPO_DIR/.env")
from hdbcli import dbapi

conn = dbapi.connect(
    address=os.environ["HANA_HOST"],
    port=int(os.environ["HANA_PORT"]),
    user=os.environ["HANA_USER"],
    password=os.environ["HANA_PASSWORD"],
    encrypt=True,
)
cur = conn.cursor()
cur.execute("SELECT VERSION FROM M_DATABASE")
print("Connected. HANA version:", cur.fetchone()[0])
conn.close()
EOF

log "Done — $SERVICE is up and accepting connections."
