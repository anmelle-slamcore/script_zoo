#!/bin/sh

if [ "$#" -eq 0 ]; then
    echo "Usage: $0 <command> [args...]"
    exit 1
fi

child_pid=""

on_sigint() {
    echo "Caught SIGINT, forwarding to child and exiting"
    if [ -n "$child_pid" ]; then
        kill -INT "$child_pid" 2>/dev/null
        wait "$child_pid" 2>/dev/null
    fi
    exit 130
}

trap on_sigint INT

while :; do

    iter=$((iter + 1))
    ts=$(date '+%Y-%m-%d %H:%M:%S')
    echo "--------------------------------------------------------------------------------"
    echo "[$ts] Run $iter"
    echo "--------------------------------------------------------------------------------"

    "$@" &
    child_pid=$!

    wait "$child_pid"
    rc=$?

    child_pid=""

    if [ "$rc" -ne 0 ]; then
        echo "Command exited with code $rc"
        exit "$rc"
    fi
done
