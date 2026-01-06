#!/usr/bin/env bash

# disable tracing capture
echo 0 | sudo tee  /tracing/tracing_on

# clear older traces
echo | sudo tee /tracing/trace

# Important to correlate to dmesg or journalctl -k -b -o short-monotonic
echo boot | sudo tee  /tracing/trace_clock

if [ "$1" = "true" ] || [ "$1" = "1" ] || [ "$1" = "on" ]; then
  echo "Enabling traces"
  enable=1
else
  echo "Disabling traces"
  enable=0
fi

enable_event () {
  echo $enable | sudo tee  /tracing/events/$1/enable > /dev/null
}

# tegra_capture
enable_event tegra_capture/capture_event_eof
enable_event tegra_capture/capture_event_error
enable_event tegra_capture/capture_event_isp_done
enable_event tegra_capture/capture_event_isp_error
enable_event tegra_capture/capture_event_report_program
enable_event tegra_capture/capture_event_reschedule
enable_event tegra_capture/capture_event_reschedule_isp
enable_event tegra_capture/capture_event_sof
enable_event tegra_capture/capture_event_suspend
enable_event tegra_capture/capture_event_suspend_isp
enable_event tegra_capture/capture_event_wdt
enable_event tegra_capture/capture_ivc_notify
enable_event tegra_capture/capture_ivc_recv
enable_event tegra_capture/capture_ivc_send
enable_event tegra_capture/capture_ivc_send_error

# camera_common
enable_event camera_common/camera_common_s_power
enable_event camera_common/camera_task_log
enable_event camera_common/csi_s_power
enable_event camera_common/csi_s_stream
enable_event camera_common/isp_task_submit
enable_event camera_common/tegra_channel_capture_done
enable_event camera_common/tegra_channel_capture_frame
enable_event camera_common/tegra_channel_capture_setup
enable_event camera_common/tegra_channel_close
enable_event camera_common/tegra_channel_notify_status_callback
enable_event camera_common/tegra_channel_open
enable_event camera_common/tegra_channel_set_power
enable_event camera_common/tegra_channel_set_stream
enable_event camera_common/vi_task_submit

# tegra_rtcpu
enable_event tegra_rtcpu/isp_task_begin
enable_event tegra_rtcpu/isp_task_end
enable_event tegra_rtcpu/rtcpu_armv7_exception
enable_event tegra_rtcpu/rtcpu_bulk
enable_event tegra_rtcpu/rtcpu_dbg_enter
enable_event tegra_rtcpu/rtcpu_dbg_exit
enable_event tegra_rtcpu/rtcpu_dbg_set_loglevel
enable_event tegra_rtcpu/rtcpu_dbg_unknown
enable_event tegra_rtcpu/rtcpu_isp_falcon
enable_event tegra_rtcpu/rtcpu_isp_falcon_task_end
enable_event tegra_rtcpu/rtcpu_isp_falcon_task_start
enable_event tegra_rtcpu/rtcpu_isp_falcon_tile_end
enable_event tegra_rtcpu/rtcpu_isp_falcon_tile_start
enable_event tegra_rtcpu/rtcpu_nvcsi_intr
enable_event tegra_rtcpu/rtcpu_perf_counters
enable_event tegra_rtcpu/rtcpu_perf_reset
enable_event tegra_rtcpu/rtcpu_start
enable_event tegra_rtcpu/rtcpu_start_scheduler
enable_event tegra_rtcpu/rtcpu_string
enable_event tegra_rtcpu/rtcpu_target_init
enable_event tegra_rtcpu/rtcpu_unknown
enable_event tegra_rtcpu/rtcpu_vinotify_error
enable_event tegra_rtcpu/rtcpu_vinotify_event
enable_event tegra_rtcpu/rtcpu_vinotify_event_ts64
enable_event tegra_rtcpu/vi_frame_begin
enable_event tegra_rtcpu/vi_frame_end

# host1x
enable_event host1x/host1x_cdma_begin
enable_event host1x/host1x_cdma_end
enable_event host1x/host1x_cdma_push
enable_event host1x/host1x_cdma_push_gather
enable_event host1x/host1x_cdma_push_wide
enable_event host1x/host1x_channel_open
enable_event host1x/host1x_channel_release
enable_event host1x/host1x_channel_submit
enable_event host1x/host1x_channel_submit_complete
enable_event host1x/host1x_channel_submitted
# too verbose
# enable_event host1x/host1x_syncpt_load_min
enable_event host1x/host1x_syncpt_wait_check
enable_event host1x/host1x_wait_cdma

enable_event clk/clk_set_duty_cycle_complete
enable_event clk/clk_set_duty_cycle
enable_event clk/clk_set_phase
enable_event clk/clk_set_phase_complete
enable_event clk/clk_set_rate
enable_event clk/clk_set_rate_complete
enable_event clk/clk_set_min_rate
enable_event clk/clk_set_max_rate

# i2c of ar0234
i2c_filter='adapter_nr == 2 && (addr == 0x18 || addr == 0x10)'
echo $i2c_filter | sudo tee /tracing/events/i2c/i2c_read/filter
echo $i2c_filter | sudo tee /tracing/events/i2c/i2c_reply/filter
echo $i2c_filter | sudo tee /tracing/events/i2c/i2c_write/filter
echo 'adapter_nr == 2' | sudo tee /tracing/events/i2c/i2c_result/filter
enable_event i2c/i2c_read
enable_event i2c/i2c_reply
enable_event i2c/i2c_write
enable_event i2c/i2c_result

# Remember these before argus...
# export enableCamPclLogs=5
# export enableCamScfLogs=5

sudo modprobe rtcpu_debug

echo 2 | sudo tee /sys/kernel/debug/camrtc/log-level

# echo 30720 > /sys/kernel/debug/tracing/buffer_size_kb
echo 65536 > /sys/kernel/debug/tracing/buffer_size_kb

# rtos
enable_event freertos/rtos_blocking_on_queue_receive
enable_event freertos/rtos_blocking_on_queue_send
enable_event freertos/rtos_create_counting_semaphore
enable_event freertos/rtos_create_counting_semaphore_failed
enable_event freertos/rtos_create_mutex
enable_event freertos/rtos_create_mutex_failed
enable_event freertos/rtos_event_group_clear_bits
enable_event freertos/rtos_event_group_clear_bits_from_isr
enable_event freertos/rtos_event_group_create
enable_event freertos/rtos_event_group_create_failed
enable_event freertos/rtos_event_group_delete
enable_event freertos/rtos_event_group_set_bits
enable_event freertos/rtos_event_group_set_bits_from_isr
enable_event freertos/rtos_event_group_sync_block
enable_event freertos/rtos_event_group_sync_end
enable_event freertos/rtos_event_group_wait_bits_block
enable_event freertos/rtos_event_group_wait_bits_end
enable_event freertos/rtos_free
enable_event freertos/rtos_give_mutex_recursive
enable_event freertos/rtos_give_mutex_recursive_failed
enable_event freertos/rtos_increase_tick_count
enable_event freertos/rtos_low_power_idle_begin
enable_event freertos/rtos_low_power_idle_end
enable_event freertos/rtos_malloc
enable_event freertos/rtos_moved_task_to_ready_state
enable_event freertos/rtos_pend_func_call
enable_event freertos/rtos_pend_func_call_from_isr
enable_event freertos/rtos_queue_create
enable_event freertos/rtos_queue_create_failed
enable_event freertos/rtos_queue_delete
enable_event freertos/rtos_queue_peek
enable_event freertos/rtos_queue_peek_from_isr
enable_event freertos/rtos_queue_peek_from_isr_failed
enable_event freertos/rtos_queue_receive
enable_event freertos/rtos_queue_receive_failed
enable_event freertos/rtos_queue_receive_from_isr
enable_event freertos/rtos_queue_receive_from_isr_failed
enable_event freertos/rtos_queue_registry_add
enable_event freertos/rtos_queue_send
enable_event freertos/rtos_queue_send_failed
enable_event freertos/rtos_queue_send_from_isr
enable_event freertos/rtos_queue_send_from_isr_failed
enable_event freertos/rtos_take_mutex_recursive
enable_event freertos/rtos_take_mutex_recursive_failed
enable_event freertos/rtos_task_create
enable_event freertos/rtos_task_create_failed
enable_event freertos/rtos_task_delay
enable_event freertos/rtos_task_delay_until
enable_event freertos/rtos_task_delete
enable_event freertos/rtos_task_increment_tick
enable_event freertos/rtos_task_priority_disinherit
enable_event freertos/rtos_task_priority_inherit
enable_event freertos/rtos_task_priority_set
enable_event freertos/rtos_task_resume
enable_event freertos/rtos_task_resume_from_isr
enable_event freertos/rtos_task_suspend
enable_event freertos/rtos_task_switched_in
enable_event freertos/rtos_task_switched_out
enable_event freertos/rtos_timer_command_received
enable_event freertos/rtos_timer_command_send
enable_event freertos/rtos_timer_create
enable_event freertos/rtos_timer_create_failed
enable_event freertos/rtos_timer_expired

# re-enable tracing capture
echo 1 | sudo tee  /tracing/tracing_on
