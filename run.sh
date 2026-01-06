#!/usr/bin/env bash

for i in {1..100}; do
    t=$(date)
    echo "Run $i $t"

    "$@" &
    CMD_PID=$!

    sleep $1

    echo "Sending SIGINT to PID $CMD_PID"
    kill -INT "$CMD_PID" 2>/dev/null

    wait "$CMD_PID" 2>/dev/null
done
