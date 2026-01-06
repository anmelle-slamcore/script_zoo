#!/usr/bin/env python3

import itertools
from pathlib import Path
import argparse
import csv
from jtop import jtop
import time
from datetime import datetime, timezone

def count_cpus():
  with jtop() as jetson:
    if jetson.ok():
      return len(jetson.cpu['cpu'])
  raise RuntimeError("Failed to get CPU count")

def parse_irq(target):
  with open( "/proc/interrupts", "r") as f:
    lines = f.readlines()
    for line in lines:
      if target not in line:
        continue

      irq_part, rest = line.split(":", 1)
      irq = irq_part.strip()
      fields = rest.split()

      cpu_counts = []
      i = 0
      while i < len(fields) and fields[i].isdigit():
          cpu_counts.append(int(fields[i]))
          i += 1

      return {
          "irq": irq,
          "total": sum(cpu_counts),
          "per_cpu": cpu_counts,
      }
  raise RuntimeError(f"Failed to get irq {target} info")

def create_writer(path, header):
  ofs = open(path, "w")
  csv_writer = csv.writer(ofs)
  csv_writer.writerow(header)
  return (csv_writer, ofs)

def rotate_writers(root_dir, num_cpus, i2c_irq, t_ns):
  # dt = datetime.fromtimestamp(t_ns*1e-9, tz=timezone.utc)
  # ts  = dt.strftime("%Y%m%d_%H%M%S")
  timestamp = f"{t_ns}"

  writers = {}
  headers_cpu = [
    "time",
    "user",
    "nice",
    "system",
    "idle",
    "iowait",
    "irq",
    "softirq",
  ]
  for i in range(0, num_cpus):
    headers_cpu.extend([
      f"cpu{i}_freq_min",
      f"cpu{i}_freq_max",
      f"cpu{i}_freq_cur",
      f"cpu{i}_idle_wfi",
      f"cpu{i}_user",
      f"cpu{i}_nice",
      f"cpu{i}_system",
      f"cpu{i}_idle",
      f"cpu{i}_iowait",
      f"cpu{i}_irq",
      f"cpu{i}_softirq",
    ])
  writers["cpu"] = create_writer(root_dir/"cpu"/f"{timestamp}.csv", headers_cpu)

  writers["context_switches"] = create_writer(root_dir/"context_switches"/f"{timestamp}.csv", [
    "time",
    "ctxt",
    "voluntary",
    "nonvoluntary",
  ])
  writers["gpu"] = create_writer(root_dir/"gpu"/f"{timestamp}.csv", [
    "time",
    "load",
    "freq_min",
    "freq_max",
    "freq_cur",
  ])
  writers["load"] = create_writer(root_dir/"load"/f"{timestamp}.csv", [
    "time",
    "load1",
    "load5",
    "load15",
    "running",
    "total",
  ])
  writers["temp"] = create_writer(root_dir/"temperature"/f"{timestamp}.csv", [
    "time",
    "cpu",
    "gpu",
    "soc0",
    "soc1",
    "soc2",
    "tj"
  ])
  writers[i2c_irq] = create_writer(root_dir/i2c_irq/f"{timestamp}.csv",
  [
    "time",
    "total",
  ] + [
    f"cpu{i}" for i in range(0, num_cpus)
  ])

  softirqs_headers = [f"{x}_{y}" for x, y in itertools.product(
    ["total"] + [f"CPU{i}" for i in range(0, num_cpus)],
    ["HI","TIMER","NET_TX","NET_RX","BLOCK","IRQ_POLL","TASKLET","SCHED","HRTIMER","RCU",]
    )]
  writers["softirqs"] = create_writer(root_dir/"softirqs"/f"{timestamp}.csv", [
    "time",
  ]+softirqs_headers)
  writers["irqs"] = create_writer(root_dir/"irqs"/f"{timestamp}.csv", [
    "time",
    "total",
  ])

  return writers

def read_proc_stat():
  stats = dict()
  with open("/proc/stat") as f:
    for line in f:
      if not line.startswith("cpu"):
        continue
      parts = line.split()
      cpu = parts[0]
      values = list(map(int, parts[1:8]))
      stats[cpu] = values
  return stats

def cpu_stats_diff(curr, prev, key):
  p = prev[key]
  c = curr[key]
  diffs = [c[i] - p[i] for i in range(7)]
  total = sum(diffs)
  if total != 0:
    return [100.0 * d / total for d in diffs]
  return [0.0]*7

def cpu_stats(jetson, num_cpus):
  prev_stats = read_proc_stat()

  def _gen():
    nonlocal prev_stats
    while True:
      t_ns = time.time_ns()
      curr_stats = read_proc_stat()
      jtop_cpus = jetson.cpu['cpu']
      data = [t_ns]
      data.extend(cpu_stats_diff(curr_stats, prev_stats, "cpu"))

      for i in range(0, num_cpus):
        data.extend([
          jtop_cpus[i]['freq']['min'],
          jtop_cpus[i]['freq']['max'],
          jtop_cpus[i]['freq']['cur'],
          jtop_cpus[i]['idle_state']['WFI'],
        ])
        data.extend(cpu_stats_diff(curr_stats, prev_stats, f"cpu{i}"))

      prev_stats = curr_stats
      yield data

  return _gen()

def read_ctx_switches():
  data = [0] * 3
  with open("/proc/stat") as f:
    for line in f:
      if line.startswith("ctxt"):
        data[0] = int(line.split()[1])
        break
  # Nonsense, I'd need to the offending processes
  # with open("/proc/self/status") as f:
  #   for line in f:
  #     if line.startswith("voluntary_ctxt_switches"):
  #       data[1] = int(line.split()[1])
  #     elif line.startswith("nonvoluntary_ctxt_switches"):
  #       data[2] = int(line.split()[1])
  return data

def read_total_irqs():
  with open("/proc/stat") as f:
    for line in f:
      if line.startswith("intr"):
        return int(line.split()[1])

def irqs_stats():
  prev_irqs = read_total_irqs()

  def _gen():
    nonlocal prev_irqs
    while True:
      t_ns = time.time_ns()
      curr_irqs = read_total_irqs()
      data = [t_ns, curr_irqs - prev_irqs]
      prev_irqs = curr_irqs
      yield data

  return _gen()

def read_softirqs():
  data = []
  with open("/proc/softirqs") as f:
    lines = [l.rstrip() for l in f if l.strip()]
    for line in lines[1:]:
      _, rest = line.split(":", 1)
      values = [int(v) for v in rest.split()]
      data.append(sum(values))
      for val in values:
        data.append(val)
  return data

def softirqs_stats():
  prev_stats = read_softirqs()

  def _gen():
    nonlocal prev_stats
    while True:
      t_ns = time.time_ns()
      curr_stats = read_softirqs()
      data = [t_ns]
      data.extend([(curr_stats[i] - prev_stats[i]) for i in range(0, len(curr_stats))])
      prev_stats = curr_stats
      yield data

  return _gen()

def ctx_switches_stats():
  prev_stats = read_ctx_switches()

  def _gen():
    nonlocal prev_stats
    while True:
      t_ns = time.time_ns()
      curr_stats = read_ctx_switches()
      data = [t_ns] + [(curr_stats[i] - prev_stats[i]) for i in range(0, len(curr_stats))]
      prev_stats = curr_stats
      yield data

  return _gen()

def temp_stats(jetson):
  def _gen():
    while True:
      t_ns = time.time_ns()
      temp = jetson.temperature
      data = [
        t_ns,
        temp['cpu']['temp'],
        temp['gpu']['temp'],
        temp['soc0']['temp'],
        temp['soc1']['temp'],
        temp['soc2']['temp'],
        temp['tj']['temp'],
      ]
      yield data
  return _gen()

def gpu_stats(jetson):
  def _gen():
    while True:
      t_ns = time.time_ns()
      gpu = jetson.gpu['gpu']
      data = [
        t_ns,
        gpu['status']['load'],
        gpu['freq']['min'],
        gpu['freq']['max'],
        gpu['freq']['cur'],
      ]
      yield data
  return _gen()

def load_stats():
  def _gen():
    while True:
      t_ns = time.time_ns()
      with open("/proc/loadavg") as f:
        l = f.read().split()
        ll = l[3].split("/")
      data = [
        t_ns,
        float(l[0]),
        float(l[1]),
        float(l[2]),
        int(ll[0]),
        int(ll[1]),
      ]
      yield data
  return _gen()

def read_interrupt_stats(i2c_irq):
  with open( "/proc/interrupts", "r") as f:
    lines = f.readlines()
    for line in lines:
      if i2c_irq not in line:
        continue
      _, rest = line.split(":", 1)
      fields = rest.split()
      cpu_counts = []
      i = 0
      while i < len(fields) and fields[i].isdigit():
          cpu_counts.append(int(fields[i]))
          i += 1
      return sum(cpu_counts), cpu_counts

def interrupts_stats(i2c_irq):
  prev_total, prev_cpus = read_interrupt_stats(i2c_irq)

  def _gen():
    while True:
      nonlocal prev_total
      nonlocal prev_cpus
      t_ns = time.time_ns()
      curr_total, curr_cpus = read_interrupt_stats(i2c_irq)
      data = [
        t_ns,
        curr_total - prev_total,
      ] + [curr_cpus[i] - prev_cpus[i] for i in range(0, len(curr_cpus)) ]
      prev_total, prev_cpus = curr_total, curr_cpus
      yield data
  return _gen()

def make_dirs(root_dir, num_cpus, i2c_irq):
  root_dir.mkdir(exist_ok=False)
  (root_dir/"cpu").mkdir()
  (root_dir/i2c_irq).mkdir()
  (root_dir/"irqs").mkdir()
  (root_dir/"softirqs").mkdir()
  (root_dir/"context_switches").mkdir()
  (root_dir/"temperature").mkdir()
  (root_dir/"gpu").mkdir()
  (root_dir/"load").mkdir()

def main():
  parser = argparse.ArgumentParser(description="")
  # stats_trace_$(date +%Y%m%d_%H%M%S)
  parser.add_argument("-o", "--output", help="Output directory", required=True)
  parser.add_argument("-t", "--interval", help="", required=False, type=float, default=1.0)
  parser.add_argument("-j", "--journal", help="", required=False, type=float, default=60.0)
  args = parser.parse_args()

  root_dir = Path(args.output)
  num_cpus = count_cpus()
  i2c_irq = "3180000.i2c"

  make_dirs(root_dir, num_cpus, i2c_irq)

  print(f"CPU count: {num_cpus}")
  print(parse_irq(i2c_irq))

  t_last_rot = time.time_ns()
  writers = rotate_writers(root_dir, num_cpus, i2c_irq, t_last_rot)

  journal_every_s = float(args.journal) # seconds

  print(f"Writing to {args.output} every {args.interval} seconds, journal every  {args.journal}")
  print("Ctrl+C to exit")
  max_retries = 10
  with jtop(interval=float(args.interval)) as jetson:

    try:
      cpu_stats_gen = cpu_stats(jetson, num_cpus)
      ctx_switches_stats_gen = ctx_switches_stats()
      gpu_stats_gen = gpu_stats(jetson)
      load_stats_gen = load_stats()
      temp_stats_gen = temp_stats(jetson)
      i2c_irq_gen = interrupts_stats(i2c_irq)
      irqs_gen = irqs_stats()
      softirqs_gen = softirqs_stats()

      while True:
        if jetson.ok():
          t_ns = time.time_ns()

          if (t_ns - t_last_rot)*1e-9 > journal_every_s:
            t_last_rot = t_ns
            writers = rotate_writers(root_dir, num_cpus, i2c_irq, t_last_rot)

          # start = time.perf_counter()
          writers["cpu"][0].writerow(next(cpu_stats_gen))
          writers["context_switches"][0].writerow(next(ctx_switches_stats_gen))
          writers["gpu"][0].writerow(next(gpu_stats_gen))
          writers["load"][0].writerow(next(load_stats_gen))
          writers["temp"][0].writerow(next(temp_stats_gen))
          writers[i2c_irq][0].writerow(next(i2c_irq_gen))
          writers["irqs"][0].writerow(next(irqs_gen))
          writers["softirqs"][0].writerow(next(softirqs_gen))
          # end = time.perf_counter()
          # print(f"{1000.0 * (end - start):.3f}ms")
        else:
          max_retries -= 1
          if max_retries <= 0:
            print(f"jtop is not OK {max_retries}")
            break
          else:
            time.sleep(float(args.interval))
            continue

    except KeyboardInterrupt:
      pass
    finally:
      print("Exiting.")

if __name__ == "__main__":
    main()