#!/bin/bash

REMOTE_USER="slamcore"
PASSWORD="slamcore"

REMOTE_HOST=$1
remote_duration=$2
max_remote_iter=$3

outer_iters=10
inner_iters=10

for ((j=0; j<${outer_iters}; j++)); do

  t=$(date)
  echo "================================================================================"
  echo "Reboot $j [$t]"
  echo "================================================================================"

  sshpass -p ${PASSWORD} \
    ssh -o StrictHostKeyChecking=no ${REMOTE_USER}@${REMOTE_HOST}  \
    "echo '${PASSWORD}' | sudo -S -p '' sudo reboot now"

  sleep 10

  echo "Waiting for $REMOTE_HOST..."

  while ! nc -z "$REMOTE_HOST" 22 >/dev/null 2>&1; do
    sleep 5
  done

  echo "$REMOTE_HOST is back online..."
  sleep 5

  for ((i=0; i<${inner_iters}; i++)); do

    ts=$(date +%Y%m%d_%H%M%S)

    echo "================================================================================"
    echo "Experiment $i [$ts]"
    echo "================================================================================"

    sshpass -p ${PASSWORD} \
      ssh -o StrictHostKeyChecking=no ${REMOTE_USER}@${REMOTE_HOST}  \
      "echo '${PASSWORD}' | sudo -S -p '' /home/slamcore/iio_experiment.sh ${remote_duration} ${max_remote_iter}"

  done

  echo "================================================================================"
  echo "Done boot $j [$t]"
  echo "================================================================================"
done

echo "================================================================================"
echo "ALL DONE"
echo "================================================================================"