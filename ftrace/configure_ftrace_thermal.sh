#!/usr/bin/env bash

# disable tracing capture
echo 0 | sudo tee  /tracing/tracing_on

# clear older traces
echo | sudo tee /tracing/trace

# Important to correlate to dmesg or journalctl -k -b -o short-monotonic
echo boot | sudo tee  /tracing/trace_clock

if [ "$1" = "true" ] || [ "$1" = "1" ] || [ "$1" = "on" ]; then
  echo "Enabling thermal traces"
  enable=1
else
  echo "Disabling thermal traces"
  enable=0
fi

# triggered whenever a cooling device (cdev) is updated
echo $enable | sudo tee /tracing/events/thermal/cdev_update/enable

# triggered when the thermal subsystem queries the CPU power consumption
echo $enable | sudo tee /tracing/events/thermal/thermal_power_cpu_get_power/enable

# triggered when a CPU power limit is applied.
echo $enable | sudo tee /tracing/events/thermal/thermal_power_cpu_limit/enable

# triggered when querying the power usage of a devfreq-managed device
echo $enable | sudo tee /tracing/events/thermal/thermal_power_devfreq_get_power/enable

# triggered when the thermal subsystem applies a power limit to a devfreq device
echo $enable | sudo tee /tracing/events/thermal/thermal_power_devfreq_limit/enable

# triggered whenever a temperature reading is sampled from a thermal zone.
echo 0| sudo tee /tracing/events/thermal/thermal_temperature/enable

# triggered when a thermal trip point is reached.
echo $enable | sudo tee /tracing/events/thermal/thermal_zone_trip/enable

# triggered when the power allocator calculates or updates the power budget for devices
echo $enable | sudo tee /tracing/events/thermal_power_allocator/thermal_power_allocator/enable

# triggered when the power allocator logs which process (PID) is consuming the power or is associated with a certain power usage.
echo $enable | sudo tee /tracing/events/thermal_power_allocator/thermal_power_allocator_pid/enable

# re-enable tracing capture
echo 1 | sudo tee  /tracing/tracing_on

