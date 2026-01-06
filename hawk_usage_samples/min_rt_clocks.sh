#!/usr/bin/env bash

set -e

# Maximize and lock rate of certain camera-related clocks.
#
# Glossary:
#   vi    : video input
#   isp   : image signal processor
#   nvcsi : camera serial interface
#   emc   : external memory controller
#   rtcpu : real-time cpu
#
# https://forums.developer.nvidia.com/t/nvargus-daemon-hangs-after-scf-error-invalidstate-corr-error-received-for-sensor-4-continuing/274160
# https://elinux.org/Jetson/l4t/Camera_BringUp
#
# These clock settings are also recommended by Leopard Imaging.

# Display min and max rates per clock
display_rate() {
  min=$(cat "/sys/kernel/debug/bpmp/debug/${1}/min_rate")
  max=$(cat "/sys/kernel/debug/bpmp/debug/${1}/max_rate")
  echo "${1}: [$min, $max]"
}

display_rate clk/vi
display_rate clk/isp
display_rate clk/nvcsi
display_rate clk/emc

# Lock rates
echo 1 > /sys/kernel/debug/bpmp/debug/clk/vi/mrq_rate_locked
echo 1 > /sys/kernel/debug/bpmp/debug/clk/isp/mrq_rate_locked
echo 1 > /sys/kernel/debug/bpmp/debug/clk/nvcsi/mrq_rate_locked
echo 1 > /sys/kernel/debug/bpmp/debug/clk/emc/mrq_rate_locked

# Set rates to min available
# cat /sys/kernel/debug/bpmp/debug/clk/vi/min_rate    | tee /sys/kernel/debug/bpmp/debug/clk/vi/rate
cat /sys/kernel/debug/bpmp/debug/clk/nvcsi/min_rate | tee /sys/kernel/debug/bpmp/debug/clk/nvcsi/rate
# cat /sys/kernel/debug/bpmp/debug/clk/isp/min_rate   | tee /sys/kernel/debug/bpmp/debug/clk/isp/rate
# cat /sys/kernel/debug/bpmp/debug/clk/emc/min_rate   | tee /sys/kernel/debug/bpmp/debug/clk/emc/rate

# Do not let the rtcpu sleep
echo on > /sys/devices/platform/*rtcpu/power/control

# Print out values after changes
echo "vi    clk rate locked: $(cat /sys/kernel/debug/bpmp/debug/clk/vi/mrq_rate_locked)"
echo "vi    clk rate       : $(cat /sys/kernel/debug/bpmp/debug/clk/vi/rate)"
echo "isp   clk rate locked: $(cat /sys/kernel/debug/bpmp/debug/clk/isp/mrq_rate_locked)"
echo "isp   clk rate       : $(cat /sys/kernel/debug/bpmp/debug/clk/isp/rate)"
echo "nvcsi clk rate locked: $(cat /sys/kernel/debug/bpmp/debug/clk/nvcsi/mrq_rate_locked)"
echo "nvcsi clk rate       : $(cat /sys/kernel/debug/bpmp/debug/clk/nvcsi/rate)"
echo "emc   clk rate locked: $(cat /sys/kernel/debug/bpmp/debug/clk/emc/mrq_rate_locked)"
echo "emc   clk rate       : $(cat /sys/kernel/debug/bpmp/debug/clk/emc/rate)"
echo "rtcpu pwr ctrl       : $(cat /sys/devices/platform/*rtcpu/power/control)"