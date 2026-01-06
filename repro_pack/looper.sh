#!/usr/bin/env bash

if [ "$#" -eq 0 ]; then
    echo "Usage: $0 <max_iter> <command> [args...]"
    exit 1
fi

max_iter=${1:-0}
shift || true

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

iter=0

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

    if [ "$max_iter" -gt 0 ] && [ "$iter" -gt "$max_iter" ]; then
        echo "Reached max_iter=$max_iter, exiting."
        exit 0
    fi
done
