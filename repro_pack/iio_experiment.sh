#!/usr/bin/env bash

duration=$1
max_iter=$2

./looper.sh \
  $max_iter \
  ./simple_app dataset \
  -u ./data/datasets/20240911_automated_testing_office_sequence \
  --ts 1.0 \
  --perception-plugin ./slamcore-perception_25.08.13-l4t3643p1_arm64/libslamcore_perception.so &
simple_app_pid=$!

./looper $max_iter ./iio_client acc $duration &
acc_client_pid=$!

./looper $max_iter ./iio_client gyr $duration &
gyr_client_pid=$!

wait "$acc_client_pid"
rc=$?
echo "iio_client acc exited with code $rc"

wait "$gyr_client_pid"
rc=$?
echo "iio_client gyr exited with code $rc"

kill -INT "$simple_app_pid" 2>/dev/null

exit 0
