#!/bin/bash

REMOTE_USER="slamcore"
REMOTE_HOST="sc-aware-jqalb037-2.homenet.telecomitalia.it"
PASSWORD="slamcore"

mkdir -p remote_experiments_data

for j in {1..10}; do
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

  for i in {1..10}; do

    ts=$(date +%Y%m%d_%H%M%S)

    # kernel_ftrace_file="kernel_ftrace_${ts}.bin"
    argus_ftrace_file="argus_trace_${ts}.txt"
    cam_run_for_s=120
    imu_run_for_s=240

    echo "================================================================================"
    echo "Experiment $i [$ts]"
    echo "================================================================================"

    # sshpass -p ${PASSWORD} \
    #   ssh -o StrictHostKeyChecking=no ${REMOTE_USER}@${REMOTE_HOST}  \
    #   "echo '${PASSWORD}' | sudo -S -p '' /home/slamcore/experiments.sh ${kernel_ftrace_file} ${argus_ftrace_file} ${cam_run_for_s} ${imu_run_for_s}"

    sshpass -p ${PASSWORD} \
      ssh -o StrictHostKeyChecking=no ${REMOTE_USER}@${REMOTE_HOST}  \
      "echo '${PASSWORD}' | sudo -S -p '' /home/slamcore/simple_experiments.sh ${argus_ftrace_file} ${cam_run_for_s} ${imu_run_for_s}"

    # scp ${REMOTE_USER}@${REMOTE_HOST}:/home/${REMOTE_USER}/${kernel_ftrace_file} ./remote_experiments_data/
    scp ${REMOTE_USER}@${REMOTE_HOST}:/home/${REMOTE_USER}/${argus_ftrace_file} ./remote_experiments_data/

    # sshpass -p ${PASSWORD} \
    #   ssh -o StrictHostKeyChecking=no ${REMOTE_USER}@${REMOTE_HOST}  \
    #   "echo '${PASSWORD}' | sudo -S -p '' sudo rm -rf ${kernel_ftrace_file}"
    sshpass -p ${PASSWORD} \
      ssh -o StrictHostKeyChecking=no ${REMOTE_USER}@${REMOTE_HOST}  \
      "echo '${PASSWORD}' | sudo -S -p '' sudo rm -rf ${argus_ftrace_file}"

  done

  echo "================================================================================"
  echo "Done boot $j [$t]"
  echo "================================================================================"
done

echo "================================================================================"
echo "ALL DONE"
echo "================================================================================"