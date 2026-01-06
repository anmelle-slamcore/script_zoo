#!/usr/bin/env bash

# ./kernel_ftrace_$(date +%Y%m%d_%H%M%S).bin
kernel_ftrace_file=$1
# ./argus_trace_$(date +%Y%m%d_%H%M%S).txt
argus_ftrace_file=$2
cam_run_for_s=$3 # 10
imu_run_for_s=$4 # 30

sudo pkill -f ftrace_record
docker stop slamcore-aware-app-1

echo "Start webui with dataset"
docker compose -f docker-compose.yml up -d

sleep 20

echo "Configure tracing"
sudo ./configure_ftrace_tegra_cam.sh  on

echo "Start tracing"
echo | sudo tee /tracing/trace
sudo ./ftrace_record.py -o ${kernel_ftrace_file} > /dev/null 2>&1 &
ftrace_record_pid=$!

echo "Start IMU runner (max ${imu_run_for_s} seconds)"
./imu_usage_sample ${imu_run_for_s} > /dev/null 2>&1 &
imu_usage_sample_pid=$!

sleep 5

echo "Start Camera runner (max ${cam_run_for_s} seconds)"
export enableCamPclLogs=5
export enableCamScfLogs=5

./camera_usage_sample_nvargus ${cam_run_for_s} > ${argus_ftrace_file} 2>&1
camera_runner_ret=$?

echo "Stop IMU runner"
sudo kill -INT "${imu_usage_sample_pid}"
echo "Wait for IMU runner"
wait "${imu_usage_sample_pid}" 2>/dev/null

sleep 10

echo "Stop tracing"
sudo kill -TERM "$ftrace_record_pid"
sudo pkill -TERM -f ftrace_record
while pgrep -f "ftrace_record" >/dev/null 2>&1; do
    echo "Waiting for ftrace_record to exit..."
    sleep 5
done

echo "Stop webui with dataset"
docker stop slamcore-aware-app-1

echo "################"
echo "Camera runner: ${camera_runner_ret}"
echo "${kernel_ftrace_file}"
echo "${argus_ftrace_file}"
echo "################"

exit ${camera_runner_ret}
