#!/bin/bash

logfile=$1

PATTERNS=(
  "i2c read error"
  "Failed to read sample of sensor"
  "i2c write failed"
)

echo "# start_ns=$(date +%s%N)" >> "$logfile"

journalctl -kf -b -o short-monotonic | while read -r line; do
    for pat in "${PATTERNS[@]}"; do
        if echo "$line" | grep -q "$pat"; then
            ts=$(echo "$line" | awk -F'[][]' '{print $2}')
            echo "$ts $line" >> "$logfile"
        fi
    done
done
