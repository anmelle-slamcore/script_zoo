#!/usr/bin/env bash

# file metrics file metrics...

srcdir=$1

plot_temperature() {
  experiment=$1
  experiment_dir="${experiment}/temperature/"
  logs=$(ls -1 ${experiment_dir} | sort | sed "s|^|${experiment_dir}|" | tr -s '\n' ',')
  ./stats_plot.py -i "${logs}:cpu,gpu|soc0,soc1,soc2|tj" -t "temperature ${experiment}" &
}

plot_cpu_gpu() {
  experiment=$1
  experiment_cpu_dir="${experiment}/cpu/"
  experiment_gpu_dir="${experiment}/gpu/"
  experiment_temp_dir="${experiment}/temperature/"
  cpu_logs=$(ls -1 ${experiment_cpu_dir} | sort | sed "s|^|${experiment_cpu_dir}|" | tr -s '\n' ',')
  gpu_logs=$(ls -1 ${experiment_gpu_dir} | sort | sed "s|^|${experiment_gpu_dir}|" | tr -s '\n' ',')
  temp_logs=$(ls -1 ${experiment_temp_dir} | sort | sed "s|^|${experiment_temp_dir}|" | tr -s '\n' ',')
  if [ ! -z "$2" ]; then
    events="-e ${2}"
  fi

  # cpu0_freq_cur cpu1_freq_cur cpu2_freq_cur cpu3_freq_cur cpu4_freq_cur cpu5_freq_cur
  ./stats_plot.py \
    -i \
    "${cpu_logs}:user,nice,system,idle|iowait,irq,softirq|cpu0_freq_cur" \
    "${gpu_logs}:load|freq_cur" \
    "${temp_logs}:cpu,gpu,soc0,soc1,soc2,tj" \
    -t "cpu/gpu ${experiment}" \
    ${events} &

}

plot_interrupts() {
  experiment=$1
  if [ ! -z "$2" ]; then
    events="-e ${2}"
  fi

  experiment_i2c_dir="${experiment}/3180000.i2c/"
  experiment_irqs_dir="${experiment}/irqs/"
  experiment_softirqs_dir="${experiment}/softirqs/"


  i2c_logs=$(ls -1 ${experiment_i2c_dir} | sort | sed "s|^|${experiment_i2c_dir}|" | tr -s '\n' ',')
  irqs_logs=$(ls -1 ${experiment_irqs_dir} | sort | sed "s|^|${experiment_irqs_dir}|" | tr -s '\n' ',')
  softirqs_logs=$(ls -1 ${experiment_softirqs_dir} | sort | sed "s|^|${experiment_softirqs_dir}|" | tr -s '\n' ',')

  ./stats_plot.py -i \
    "${i2c_logs}:total|cpu0,cpu1,cpu2,cpu3,cpu4,cpu5" \
    "${irqs_logs}:total" \
    "${softirqs_logs}:total_HI,total_TIMER,total_NET_TX,total_NET_RX,total_BLOCK,total_IRQ_POLL,total_TASKLET" \
    -t "i2c interrupts ${experiment}" ${events} &
    # "${softirqs_logs}:total_HI,total_TIMER,total_NET_TX,total_NET_RX,total_BLOCK,total_IRQ_POLL,total_TASKLET,total_SCHED,total_HRTIMER,total_RCU" \
}

plot_ctx_switch() {
  experiment=$1
  experiment_ctx_dir="${experiment}/context_switches/"
  experiment_irq_dir="${experiment}/3180000.i2c/"
  ctx_logs=$(ls -1 ${experiment_ctx_dir} | sort | sed "s|^|${experiment_ctx_dir}|" | tr -s '\n' ',')
  irq_logs=$(ls -1 ${experiment_irq_dir} | sort | sed "s|^|${experiment_irq_dir}|" | tr -s '\n' ',')
  if [ ! -z "$2" ]; then
    events="-e ${2}"
  fi

  ./stats_plot.py \
    -i \
    "${ctx_logs}:ctxt" \
    "${irq_logs}:total|cpu0,cpu1,cpu2,cpu3,cpu4,cpu5" \
    -t "irq/ctx switches ${experiment}" \
    ${events} &
}

plot_load() {
  experiment=$1
  logs=$(ls -1 "${experiment}/load/" | sort | sed "s|^|${experiment}/load/|")
  ./stats_plot.py -m load1 plot running total -i ${logs} -t "load ${experiment}" &
}

plot() {
  # plot_${1} "baseline_003"
  # plot_${1} "camera_monitor_003"
  # plot_${1} "webui_only_003"
  plot_${1} ${2}
  # plot_${1} "acc_only_001"
  # plot_${1} "webui_camera_monitor_003" webui_camera_monitor_003/i2c_errors.csv
}

# plot cpu_gpu
# plot interrupts
# plot ctx_switch

plot cpu_gpu ${srcdir}
# plot temperature ${srcdir}
# plot gpu_usage
# plot load
# plot cpu_freq





