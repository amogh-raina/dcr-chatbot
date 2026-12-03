#!/bin/bash
set -euo pipefail
# CloudFront's ENI is in 10.72.0.0/24; keep its connected route on the primary ENI.
for attempt in $(seq 1 60); do
  LINE=$(ip -o -4 addr show scope global | awk '$4 ~ /^10[.]72[.]1[.]/ {print $2, $4; exit}')
  if [ -n "$LINE" ]; then
    DEV=$(echo "$LINE" | awk '{print $1}')
    ADDR=$(echo "$LINE" | awk '{print $2}' | cut -d/ -f1)
    ip -4 route replace default via 10.72.1.1 dev "$DEV" src "$ADDR" metric 50
    exit 0
  fi
  sleep 2
done
exit 1
