#!/usr/bin/env bash

# disable tracing capture
echo 0 | sudo tee  /tracing/tracing_on

# clear older traces
echo | sudo tee /tracing/trace

# Important to correlate to dmesg or journalctl -k -b -o short-monotonic
echo boot | sudo tee  /tracing/trace_clock

if [ "$1" = "true" ] || [ "$1" = "1" ] || [ "$1" = "on" ]; then
  echo "Enabling IMU traces"
  enable=1
else
  echo "Disabling IMU traces"
  enable=0
fi

# Configure i2c tracing (for CAM0 adapter and bmi088/ar0234 addresses)
i2c_filter='adapter_nr == 2 && (addr == 0x19 || addr == 0x69 || addr == 0x18 || addr == 0x10)'
echo $i2c_filter | sudo tee /tracing/events/i2c/i2c_read/filter
echo $i2c_filter | sudo tee /tracing/events/i2c/i2c_reply/filter
echo $i2c_filter | sudo tee /tracing/events/i2c/i2c_write/filter
echo 'adapter_nr == 2' | sudo tee /tracing/events/i2c/i2c_result/filter

# Configure IRQ tracing
# from cat /proc/interrupts we know:
# 99: 3180000.i2c
# 261: accelerometer gpio
# 262: gyroscope gpio
echo 'irq == 99 || irq == 261 || irq == 262' | sudo tee /tracing/events/irq/irq_handler_entry/filter
echo 'irq == 99 || irq == 261 || irq == 262' | sudo tee /tracing/events/irq/irq_handler_exit/filter

# Configure sched tracing
echo $(pgrep -x 'irq/99-3180000.') | sudo tee /tracing/set_ftrace_pid
echo $(pgrep -x 'irq/261-acceler') | sudo tee -a /tracing/set_ftrace_pid
echo $(pgrep -x 'irq/262-gyrosco') | sudo tee -a /tracing/set_ftrace_pid

echo 'comm == "irq/99-3180000." || comm == "irq/261-acceler" || comm == "irq/262-gyrosco"' | sudo tee /tracing/events/sched/sched_wakeup/filter
echo 'prev_comm == "irq/99-3180000." || prev_comm == "irq/261-acceler" || prev_comm == "irq/262-gyrosco" || next_comm == "irq/99-3180000." || next_comm == "irq/261-acceler" || next_comm == "irq/262-gyrosco"' | sudo tee /tracing/events/sched/sched_switch/filter

# Enable i2c tracing
echo $enable | sudo tee /tracing/events/i2c/i2c_read/enable
echo $enable | sudo tee /tracing/events/i2c/i2c_reply/enable
echo $enable | sudo tee /tracing/events/i2c/i2c_write/enable
echo $enable | sudo tee /tracing/events/i2c/i2c_result/enable

# Enable IRQ tracing
echo $enable | sudo tee /tracing/events/irq/irq_handler_entry/enable
echo $enable | sudo tee /tracing/events/irq/irq_handler_exit/enable

# Enable sched tracing
echo $enable | sudo tee /tracing/events/sched/sched_wakeup/enable
echo $enable | sudo tee /tracing/events/sched/sched_switch/enable

# re-enable tracing capture
echo 1 | sudo tee  /tracing/tracing_on

