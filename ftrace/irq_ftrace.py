#!/usr/bin/env python3

import argparse
from collections import defaultdict, namedtuple
import re
import sys
import matplotlib.pyplot as plt

# <idle>-0       [000] d..h1..  8359.255781: irq_handler_entry: irq=99 name=3180000.i2c
# <idle>-0       [000] d..h1..  8359.255781: irq_handler_exit: irq=99 ret=handled
# <idle>-0       [000] dN.h4..  8359.255782: sched_wakeup: comm=irq/99-3180000. pid=142 prio=49 target_cpu=000
# <idle>-0       [000] d...2..  8359.255784: sched_switch: prev_comm=swapper/0 prev_pid=0 prev_prio=120 prev_state=R ==> next_comm=irq/99-3180000. next_pid=142 next_prio=49
#  <...>-142     [000] d...2..  8359.255791: sched_switch: prev_comm=irq/99-3180000. prev_pid=142 prev_prio=49 prev_state=S ==> next_comm=swapper/0 next_pid=0 next_prio=120
# <idle>-0       [001] dN.h2..  8359.255791: sched_wakeup: comm=irq/261-acceler pid=430 prio=49 target_cpu=001
# <idle>-0       [001] d...2..  8359.255793: sched_switch: prev_comm=swapper/1 prev_pid=0 prev_prio=120 prev_state=R ==> next_comm=irq/261-acceler next_pid=430 next_prio=49
#  irq/261-acceler-430     [001] d...2..  8359.255800: sched_switch: prev_comm=irq/261-acceler prev_pid=430 prev_prio=49 prev_state=S ==> next_comm=kworker/1:1 next_pid=2400 next_prio=120

# Look for irq_handler_entry -> irq_handler_exit
# sched_wakeup -> sched_switch -> sched_switch
# So let's aggregate those

# irq_handler_entry = namedtuple('irq_handler_entry', 'task cpu flags timestamp_us irq name')
# irq_handler_exit = namedtuple('irq_handler_exit', 'task cpu flags timestamp_us irq ret')

class irq_handler_entry(namedtuple('irq_handler_entry', 'task cpu flags timestamp_us irq name')):
  __slots__ = ()
  def __str__(self):
      return str(f"irq_handler_entry {self.irq} {self.timestamp_us} {self.name}")
class irq_handler_exit(namedtuple('irq_handler_exit', 'task cpu flags timestamp_us irq ret')):
  __slots__ = ()
  def __str__(self):
      return str(f"irq_handler_exit {self.irq} {self.timestamp_us} {self.ret}")

irq_handler_trace = namedtuple('irq_handler_trace', 'entry exit duration')

# sched_wakeup = namedtuple('sched_wakeup', 'task cpu flags timestamp_us comm pid prio target_cpu')
class sched_wakeup(namedtuple('sched_wakeup', 'task cpu flags timestamp_us comm pid prio target_cpu')):
  __slots__ = ()
  def __str__(self):
      return str(f"sched_wakeup {self.comm} {self.timestamp_us}")


# sched_switch = namedtuple('sched_switch', 'task cpu flags timestamp_us prev_comm prev_pid prev_prio prev_state next_comm next_pid next_prio')
class sched_switch(namedtuple('sched_switch', 'task cpu flags timestamp_us prev_comm prev_pid prev_prio prev_state next_comm next_pid next_prio')):
  __slots__ = ()
  def __str__(self):
      return str(f"sched_switch {self.prev_comm}({self.prev_state}) => {self.next_comm} {self.timestamp_us}")


sched_trace = namedtuple('sched_trace', 'sched_wakeup sched_switch_enter sched_switch_exit time_to_switch duration')

def parse_sched_wakeup(line) -> sched_wakeup:
  tokens = line.split("sched_wakeup:")
  if not tokens or len(tokens) < 2:
    return None
  l_tokens = tokens[0].split()
  r_tokens = tokens[1].split()

  if len(l_tokens) > 4:
    l_tokens[1] = f"{l_tokens[0]} {l_tokens[1]}"
    l_tokens = l_tokens[1:]

  task = l_tokens[0]
  cpu = l_tokens[1]
  flags = l_tokens[2]
  timestamp_us = float(l_tokens[3].removesuffix(":")) * 1e6

  comm = r_tokens[0].removeprefix("comm=").removesuffix(".")
  pid = r_tokens[1].removeprefix("pid=")
  prio = r_tokens[2].removeprefix("prio=")
  target_cpu = r_tokens[3].removeprefix("target_cpu=")

  return sched_wakeup(task, cpu, flags, timestamp_us, comm, pid, prio, target_cpu)

def parse_sched_switch(line) -> sched_switch:
  tokens = line.split("sched_switch:")
  if not tokens or len(tokens) < 2:
    return None
  l_tokens = tokens[0].split()
  r_tokens = tokens[1].split()

  if len(l_tokens) > 4:
    l_tokens[1] = f"{l_tokens[0]} {l_tokens[1]}"
    l_tokens = l_tokens[1:]

  task = l_tokens[0]
  cpu = l_tokens[1]
  flags = l_tokens[2]
  timestamp_us = float(l_tokens[3].removesuffix(":")) * 1e6

  prev_comm = r_tokens[0].removeprefix("prev_comm=").removesuffix(".")
  prev_pid = r_tokens[1].removeprefix("prev_pid=")
  prev_prio = r_tokens[2].removeprefix("prev_prio=")
  prev_state = r_tokens[3].removeprefix("prev_state=")
  next_comm = r_tokens[5].removeprefix("next_comm=").removesuffix(".")
  next_pid = r_tokens[6].removeprefix("next_pid=")
  next_prio = r_tokens[7].removeprefix("next_prio=")

  return sched_switch(task, cpu, flags, timestamp_us, prev_comm, prev_pid, prev_prio, prev_state, next_comm, next_pid, next_prio)

def parse_irq_handler(line, entry: bool):
  event = "irq_handler_entry:" if entry else "irq_handler_exit:"
  tokens = line.split(event)
  if not tokens or len(tokens) < 2:
    return None

  l_tokens = tokens[0].split()
  r_tokens = tokens[1].split()

  if len(l_tokens) > 4:
    l_tokens[1] = f"{l_tokens[0]} {l_tokens[1]}"
    l_tokens = l_tokens[1:]

  task = l_tokens[0]
  cpu = l_tokens[1]
  flags = l_tokens[2]
  timestamp_us = float(l_tokens[3].removesuffix(":")) * 1e6
  irq = int(r_tokens[0].removeprefix("irq="))
  if entry:
    name = r_tokens[1].removeprefix("name=")
    return irq_handler_entry(task, cpu, flags, timestamp_us, irq, name)
  else:
    ret = r_tokens[1].removeprefix("ret=")
    return irq_handler_exit(task, cpu, flags, timestamp_us, irq, ret)

target_irqs = [99, 261, 262]
target_tasks = ["irq/99-3180000", "irq/261-acceler", "irq/262-gyrosco"]

def parse_ftrace(file_path):

  ongoing_irqs = {k:[] for k in target_irqs}
  traces_irqs = defaultdict(list)

  ongoing_tasks = {k:[] for k in target_tasks}
  traces_tasks = defaultdict(list)

  with open(file_path, "r") as f:
    for line_number, line in enumerate(f, 1):
      line = line.strip()
      if not line or line.startswith("#"):
        continue
      if "irq_handler_entry:" in line:
        evt = parse_irq_handler(line, True)
        ongoing_irqs[evt.irq].append(evt)
        print(evt)
      elif "irq_handler_exit:" in line:
        e_evt = parse_irq_handler(line, False)
        if ongoing_irqs[e_evt.irq]:
          b_evt = ongoing_irqs[e_evt.irq].pop()
          dt = e_evt.timestamp_us - b_evt.timestamp_us
          traces_irqs[e_evt.irq].append(irq_handler_trace(b_evt, e_evt, dt))
          print(e_evt)
      elif "sched_wakeup:" in line:
        evt = parse_sched_wakeup(line)
        if evt.comm in ongoing_tasks:
          ongoing_tasks[evt.comm].append(evt)
          print(evt)
      elif "sched_switch:" in line:
        evt = parse_sched_switch(line)
        if evt.next_comm in ongoing_tasks:
          ongoing_tasks[evt.next_comm].append(evt)
          print(evt)
        elif evt.prev_comm in ongoing_tasks:
          if len(ongoing_tasks[evt.prev_comm]) >= 2:
            evt_switch_enter = ongoing_tasks[evt.prev_comm].pop()
            evt_wakeup = ongoing_tasks[evt.prev_comm].pop()
            dt0 = evt_switch_enter.timestamp_us - evt_wakeup.timestamp_us
            dt1 = evt.timestamp_us - evt_switch_enter.timestamp_us
            traces_tasks[evt.prev_comm].append(sched_trace(evt_wakeup, evt_switch_enter, evt, dt0, dt1))
            print(evt)
      else:
        pass

  return traces_irqs, traces_tasks

def main():
  parser = argparse.ArgumentParser(description="")
  parser.add_argument("-i", "--input", help="", required=True)
  args = parser.parse_args()

  log_file = args.input
  traces_irqs, traces_tasks = parse_ftrace(log_file)
  # print(traces_irqs)
  # print(traces_tasks)

# target_irqs = [99]
# target_tasks = ["irq/99-3180000", "irq/261-acceler"]

  periods = []

  traces = traces_tasks["irq/261-acceler"]
  for i in range(1, len(traces)):
    # print(f"{entry.time_to_switch* 1e-3}ms {entry.duration* 1e-3}ms")
    dt_ms = (traces[i].sched_switch_enter.timestamp_us - traces[i-1].sched_switch_enter.timestamp_us) * 1e-3
    # periods.append(dt_ms)
    # print(f"{dt_ms} {traces[i].duration* 1e-3}")

# sched_wakeup

  # Let's see how far IRQs are...


  # plt.plot(periods)
  # plt.show()


  # print("IRQ durations:")
  # for entry in irq_durations:
  #   print(entry["duration"])

if __name__ == "__main__":
  main()
