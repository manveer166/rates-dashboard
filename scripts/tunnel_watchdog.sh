#!/bin/bash
# tunnel_watchdog.sh — keep a Cloudflare quick-tunnel pointed at Streamlit alive.
#
# Run with:
#   nohup ./scripts/tunnel_watchdog.sh > /tmp/tunnel_watchdog.log 2>&1 &
#   disown
#
# Reads:
#   - localhost:8501           (Streamlit must be running)
#
# Writes:
#   - /tmp/tunnel_url          (always contains the current public URL)
#   - /tmp/tunnel.log          (latest cloudflared stdout)
#   - /tmp/tunnel_watchdog.log (this script's own log)
#
# Behaviour:
#   1. Launch cloudflared, capture URL, write to /tmp/tunnel_url.
#   2. Every 60s, hit the public URL's /_stcore/health endpoint.
#   3. If HTTP != 200 OR cloudflared dies → kill + relaunch with a new URL.
#   4. Loops forever.

set -u

CLOUDFLARED=/opt/homebrew/bin/cloudflared
LOG=/tmp/tunnel.log
URL_FILE=/tmp/tunnel_url
LOCAL_PORT=8501
CHECK_INTERVAL=120                    # health check every 2 min (was 60s)
MAX_URL_WAIT_SEC=45                   # let cloudflared print URL (was 30s)
INITIAL_REACHABILITY_TIMEOUT=120      # let edge propagate (was ~60s)
CONSECUTIVE_FAILS_BEFORE_RESTART=3    # avoid restarting on transient blips
RATE_LIMIT_COOLDOWN=180               # if a tunnel fails to come up, wait 3min

ts() { date '+%Y-%m-%d %H:%M:%S'; }

cleanup_old_cloudflared() {
    # Kill any cloudflared that's already running (avoids duplicates)
    pkill -f "cloudflared tunnel" 2>/dev/null
    sleep 1
}

launch_tunnel() {
    cleanup_old_cloudflared
    # Truncate the log so we never grep a stale URL from a prior run
    : > "$LOG"
    echo "[$(ts)] launching cloudflared..."
    # --protocol http2 avoids the flaky QUIC/UDP path on some networks
    "$CLOUDFLARED" tunnel --protocol http2 --url "http://localhost:$LOCAL_PORT" > "$LOG" 2>&1 &
    CF_PID=$!
    echo "[$(ts)] cloudflared PID=$CF_PID"

    # Wait for the URL to appear; take the LAST URL (most recent)
    URL=""
    for ((i=0; i<MAX_URL_WAIT_SEC; i++)); do
        URL=$(grep -oE "https://[a-z0-9-]+\.trycloudflare\.com" "$LOG" 2>/dev/null | tail -1)
        [ -n "$URL" ] && break
        sleep 1
    done

    if [ -z "$URL" ]; then
        echo "[$(ts)] URL never appeared — restarting"
        kill $CF_PID 2>/dev/null
        return 1
    fi

    # Wait for the URL to be actually reachable (edge propagation can be 30-90s)
    deadline=$((SECONDS + INITIAL_REACHABILITY_TIMEOUT))
    HTTP=000
    while [ $SECONDS -lt $deadline ]; do
        HTTP=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "$URL/_stcore/health" 2>/dev/null)
        [ "$HTTP" = "200" ] && break
        sleep 5
    done

    if [ "$HTTP" = "200" ]; then
        echo "$URL" > "$URL_FILE"
        echo "[$(ts)] tunnel up + reachable → $URL"
        return 0
    else
        echo "[$(ts)] tunnel never became reachable (HTTP $HTTP) — backing off ${RATE_LIMIT_COOLDOWN}s before retry"
        kill $CF_PID 2>/dev/null
        # Long cooldown to avoid hammering Cloudflare's rate limiter
        sleep $RATE_LIMIT_COOLDOWN
        return 1
    fi
}

main_loop() {
    while true; do
        launch_tunnel || continue   # sleep already done inside on failure

        # Watch the tunnel — only restart on N consecutive health failures
        # OR if cloudflared process dies. Transient Cloudflare edge blips
        # (HTTP 530, 502) shouldn't tear down a working tunnel.
        fails=0
        while kill -0 "$CF_PID" 2>/dev/null; do
            sleep $CHECK_INTERVAL
            URL=$(cat "$URL_FILE" 2>/dev/null)
            if [ -n "$URL" ]; then
                HTTP=$(curl -s -o /dev/null -w '%{http_code}' --max-time 8 "$URL/_stcore/health" 2>/dev/null)
                if [ "$HTTP" = "200" ]; then
                    fails=0
                else
                    fails=$((fails + 1))
                    echo "[$(ts)] health check $fails/$CONSECUTIVE_FAILS_BEFORE_RESTART (HTTP $HTTP)"
                    if [ "$fails" -ge "$CONSECUTIVE_FAILS_BEFORE_RESTART" ]; then
                        echo "[$(ts)] tunnel persistently unhealthy — restarting"
                        kill "$CF_PID" 2>/dev/null
                        break
                    fi
                fi
            fi
        done

        echo "[$(ts)] cloudflared exited — restarting in 10s"
        sleep 10
    done
}

main_loop
