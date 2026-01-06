#!/usr/bin/env python3
import time
import csv
import os

INTERVAL = 1.0
OUTFILE = "cpu_contention.csv"

# ---------- helpers ----------

def read_file(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except Exception:
        return None

def read_proc_stat():
    stats = {}
    with open("/proc/stat") as f:
        for line in f:
            if not line.startswith("cpu"):
                continue
            parts = line.split()
            cpu = parts[0]
            values = list(map(int, parts[1:8]))
            stats[cpu] = values
    return stats

def cpu_usage(prev, curr):
    usage = {}
    for cpu in curr:
        p = prev[cpu]
        c = curr[cpu]
        diffs = [c[i] - p[i] for i in range(7)]
        total = sum(diffs)
        if total == 0:
            usage[cpu] = [0.0]*7
        else:
            usage[cpu] = [100.0 * d / total for d in diffs]
    return usage

def loadavg():
    with open("/proc/loadavg") as f:
        l = f.read().split()
        return float(l[0]), float(l[1]), float(l[2])

# def nr_running():
#     try:
#         with open("/proc/sched_debug") as f:
#             for line in f:
#                 if line.startswith("nr_running"):
#                     return int(line.split()[-1])
#     except Exception:
#         pass
#     return None

def ctxt_switches():
    with open("/proc/stat") as f:
        for line in f:
            if line.startswith("ctxt"):
                return int(line.split()[1])
    return None

def self_context_switches():
    v = iv = 0
    with open("/proc/self/status") as f:
        for line in f:
            if line.startswith("voluntary_ctxt_switches"):
                v = int(line.split()[1])
            elif line.startswith("nonvoluntary_ctxt_switches"):
                iv = int(line.split()[1])
    return v, iv

# def gpu_util():
#     v = read_file("/sys/devices/gpu.0/load")
#     return 100.0 * int(v) / 255.0 if v else None

def avg_cpu_freq():
    freqs = []
    base = "/sys/devices/system/cpu"
    for c in os.listdir(base):
        if not c.startswith("cpu") or not c[3:].isdigit():
            continue
        f = read_file(f"{base}/{c}/cpufreq/scaling_cur_freq")
        if f:
            freqs.append(int(f) / 1000.0)
    return sum(freqs)/len(freqs) if freqs else None

def gpu_freq():
    base = "/sys/devices/gpu.0/devfreq"
    if not os.path.isdir(base):
        return None, None
    for d in os.listdir(base):
        p = f"{base}/{d}"
        if os.path.isfile(f"{p}/cur_freq"):
            cur = read_file(f"{p}/cur_freq")
            maxf = read_file(f"{p}/max_freq")
            return int(cur)/1e6, int(maxf)/1e6
    return None, None

def thermal_zones():
    zones = {}
    base = "/sys/devices/virtual/thermal"
    for z in os.listdir(base):
        if not z.startswith("thermal_zone"):
            continue
        t = read_file(f"{base}/{z}/type")
        v = read_file(f"{base}/{z}/temp")
        if t and v:
            zones[t] = int(v) / 1000.0
    return zones

# def cpu_throttle_events():
#     total = 0
#     base = "/sys/devices/system/cpu"
#     for c in os.listdir(base):
#         p = f"{base}/{c}/thermal_throttle"
#         if os.path.isdir(p):
#             v = read_file(f"{p}/core_throttle_count")
#             if v:
#                 total += int(v)
#     return total

# ---------- initialization ----------

prev_cpu = read_proc_stat()
prev_ctxt = ctxt_switches()
prev_vcs, prev_ics = self_context_switches()

time.sleep(INTERVAL)

cores = sorted([c for c in prev_cpu if c.startswith("cpu") and c != "cpu"])

# ---------- main loop ----------

with open(OUTFILE, "w", newline="") as f:
    writer = csv.writer(f)

    header = [
        "timestamp",
        "load1", "load5", "load15",
        # "nr_running",
        "ctxt_switches_s",
        "voluntary_cs_s",
        "involuntary_cs_s",
        "cpu_user", "cpu_nice", "cpu_system",
        "cpu_idle", "cpu_iowait", "cpu_irq", "cpu_softirq",
        # "gpu_util_pct",
        "avg_cpu_freq_mhz",
        "cpu_temp_c",
        "gpu_temp_c",
        "soc_temp_c",
        "gpu_freq_mhz",
        "gpu_max_freq_mhz",
        # "cpu_throttle_events"
    ]

    for c in cores:
        header.append(f"{c}_util")

    writer.writerow(header)

    while True:
        ts = time.time()

        cpu = read_proc_stat()
        usage = cpu_usage(prev_cpu, cpu)

        l1, l5, l15 = loadavg()
        # nr = nr_running()

        ctxt = ctxt_switches()
        vcs, ics = self_context_switches()

        # gpu_u = gpu_util()
        avg_f = avg_cpu_freq()

        temps = thermal_zones()
        gpu_f, gpu_fmax = gpu_freq()
        # throttles = cpu_throttle_events()

        row = [
            ts,
            l1, l5, l15,
            # nr,
            ctxt - prev_ctxt if prev_ctxt else None,
            vcs - prev_vcs,
            ics - prev_ics,
        ]

        row.extend(usage["cpu"])
        # row.append(gpu_u)
        row.append(avg_f)

        row.extend([
            temps.get("CPU"),
            temps.get("GPU"),
            temps.get("SOC"),
            gpu_f,
            gpu_fmax,
            # throttles
        ])

        for c in cores:
            idle = usage[c][3]
            row.append(100.0 - idle)

        writer.writerow(row)
        f.flush()

        prev_cpu = cpu
        prev_ctxt = ctxt
        prev_vcs, prev_ics = vcs, ics

        time.sleep(INTERVAL)
