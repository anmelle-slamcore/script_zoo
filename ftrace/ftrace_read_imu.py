#!/usr/bin/env python3

import argparse
from collections import defaultdict, namedtuple
from enum import Enum
import os
import json
import select
import struct
from pathlib import Path

U32 = struct.Struct("<I")

def parse_trace(path: Path):
  with open(path, "rb") as f:
    offset = 0
    while True:
      hdr = f.read(U32.size)
      if len(hdr) == 0:
        break  # clean EOF
      if len(hdr) < U32.size:
        print(f"[parser WARNING] truncated length header at offset {offset}")
        break

      (length,) = U32.unpack(hdr)
      offset += U32.size

      data = f.read(length)
      if len(data) < length:
        print(f"[parser WARNING] truncated record at offset {offset} " f"(expected {length}, got {len(data)})")
        break

      offset += length
      yield data.decode("utf-8", errors="replace")

class i2c_write(namedtuple('i2c_write', 'adapter_nr msg_nr addr flags len data')):
  __slots__ = ()
  def __str__(self):
    return str(f"{self.adapter_nr} {self.addr} {self.data}")

  @classmethod
  def parse(cls, content):
    return i2c_write(
      adapter_nr=content[0],
      msg_nr=int(content[1].removeprefix("#")),
      addr="0x" + content[2].removeprefix("a="),
      flags=content[3].removeprefix("f="),
      len=int(content[4].removeprefix("l=")),
      data=content[5],
    )

class i2c_read(namedtuple('i2c_read', 'adapter_nr msg_nr addr flags len')):
  __slots__ = ()
  def __str__(self):
    return str(f"{self.adapter_nr} {self.addr} {self.len}")
  @classmethod
  def parse(cls, content):
    return i2c_read(
      adapter_nr=content[0],
      msg_nr=int(content[1].removeprefix("#")),
      addr="0x" + content[2].removeprefix("a="),
      flags=content[3].removeprefix("f="),
      len=int(content[4].removeprefix("l=")),
    )

class i2c_reply(namedtuple('i2c_reply', 'adapter_nr msg_nr addr flags len data')):
  __slots__ = ()
  def __str__(self):
    return str(f"{self.adapter_nr} {self.addr} {self.data}")
  @classmethod
  def parse(cls, content):
    return i2c_reply(
      adapter_nr=content[0],
      msg_nr=int(content[1].removeprefix("#")),
      addr="0x" + content[2].removeprefix("a="),
      flags=content[3].removeprefix("f="),
      len=int(content[4].removeprefix("l=")),
      data=content[5],
    )

class i2c_result(namedtuple('i2c_result', 'adapter_nr msg_nr ret')):
  __slots__ = ()
  def __str__(self):
    return str(f"{self.adapter_nr} {self.ret}")
  @classmethod
  def parse(cls, content):
    return i2c_result(
      adapter_nr=content[0],
      msg_nr=int(content[1].removeprefix("n=")),
      ret=int(content[2].removeprefix("ret=")),
    )

target_tasks = {"irq/99-3180000.", "irq/261-acceler", "irq/262-gyrosco"}

class sched_wakeup(namedtuple('sched_wakeup', 'comm pid prio target_cpu')):
  __slots__ = ()
  def __str__(self):
    return str(f"{self.comm}({self.target_cpu})")
  @classmethod
  def parse(cls, content):
    comm = content[0].removeprefix("comm=")
    if comm not in target_tasks:
      return None
    return sched_wakeup(
      comm=comm,
      pid=int(content[1].removeprefix("pid=")),
      prio=int(content[2].removeprefix("prio=")),
      target_cpu=int(content[3].removeprefix("target_cpu=")),
    )

class sched_switch(namedtuple('sched_switch', 'prev_comm prev_pid prev_prio prev_state next_comm next_pid next_prio')):
  __slots__ = ()
  def __str__(self):
    if self.prev_comm in target_tasks:
      return str(f"<< {self.prev_comm}({self.prev_state})")
    elif self.next_comm in target_tasks:
      return str(f">> {self.next_comm}")
    else:
      return ""

  @classmethod
  def parse(cls, content):
    prev_comm = content[0].removeprefix("prev_comm=")
    next_comm = content[5].removeprefix("next_comm=")
    if prev_comm not in target_tasks and next_comm not in target_tasks:
      return None
    return sched_switch(
      prev_comm=prev_comm,
      prev_pid=content[1].removeprefix("prev_pid="),
      prev_prio=content[2].removeprefix("prev_prio="),
      prev_state=content[3].removeprefix("prev_state="),
      next_comm=next_comm,
      next_pid=content[6].removeprefix("next_pid="),
      next_prio=content[7].removeprefix("next_prio="),
    )

# ['irq=261', 'name=accelerometer']
# ['irq=99', 'ret=handled']
class irq_handler_entry(namedtuple('irq_handler_entry', 'irq name')):
  __slots__ = ()
  def __str__(self):
    return str(f"{self.irq} {self.name}")
  @classmethod
  def parse(cls, content):
    return irq_handler_entry(
      irq=int(content[0].removeprefix("irq=")),
      name=content[1].removeprefix("name="),
    )
class irq_handler_exit(namedtuple('irq_handler_exit', 'irq ret')):
  __slots__ = ()
  def __str__(self):
    return str(f"{self.irq} ({self.ret})")
  @classmethod
  def parse(cls, content):
    return irq_handler_exit(
      irq=int(content[0].removeprefix("irq=")),
      ret=content[1].removeprefix("ret="),
    )

def parse_content(evt, payload):
  if evt == "i2c_write":
    return i2c_write.parse(payload)
  elif evt == "i2c_read":
    return i2c_read.parse(payload)
  elif evt == "i2c_reply":
    return i2c_reply.parse(payload)
  elif evt == "i2c_result":
    return i2c_result.parse(payload)
  elif evt == "sched_wakeup":
    return sched_wakeup.parse(payload)
  elif evt == "sched_switch":
    return sched_switch.parse(payload)
  elif evt == "irq_handler_entry":
    return irq_handler_entry.parse(payload)
  elif evt == "irq_handler_exit":
    return irq_handler_exit.parse(payload)
  return payload

class trace_event(namedtuple('trace_event', 'event timestamp task cpu flags content')):
  __slots__ = ()
  def __str__(self):
    return str(f"[{self.timestamp:.6f}] {self.event:{' '}{'<'}{20}}[{self.cpu}]: {self.content}")

  @classmethod
  def parse(cls, line):
    tokens = line.split(": ")
    evt = tokens[1].strip()
    rest = tokens[2].split()
    content = parse_content(evt, rest)
    if content is None:
      return None

    common = tokens[0].split()

    return trace_event(
      event=evt,
      task=' '.join(str(common[i]) for i in range(0, len(common) - 3)),
      cpu=int(common[-3].removeprefix("[").removesuffix("]")),
      flags=common[-2],
      timestamp=float(common[-1]),
      content=content,
    )

def parse_errors(errors_file: Path):
  errors = []
  if errors_file:
    with open(errors_file) as ifs:
      for line in ifs:
        if line.startswith("#"):
          continue
        t, data = line.split(" ", 1)
        errors.append(trace_event(
          event="i2c_error",
          timestamp=float(t),
          task=None,
          cpu=None,
          flags=None,
          content=data.strip().removeprefix(f"[{t}]").strip()
        ))
  return errors

def parse_trace_and_events(trace_file: Path, errors_file: Path):
  errors = parse_errors(errors_file)
  e_idx = 0

  for line in parse_trace(trace_file):
    try:
      if "LOST" in line:
        print(line)
        continue

      evt = trace_event.parse(line)
      if evt is not None:
        while e_idx < len(errors) and errors[e_idx].timestamp < evt.timestamp:
          yield errors[e_idx]
          e_idx += 1
        yield evt
    except Exception as e:
      print("Error at line:")
      print(line)
      print(e)
      break

# [57386.539799] irq_handler_entry   [0]: 261 accelerometer
# wait for handled
# [57386.539800] irq_handler_exit    [0]: 261 (handled)
# i2c_reply           [3]: i2c-2 0x069 [02-00-f4-ff-08-00]
# wait for result
# [57386.540514] i2c_result          [3]: i2c-2 2
class IMUTrace:
  class _State(Enum):
      wait_for_irq_handler_entry = 1
      wait_for_i2c_reply = 2
      # wait_for_i2c_result = 3
      wait_for_sched_switch_out = 4

  def __init__(self, irq, addr, prev_comm):
    self.__irq: int = irq
    self.__addr: str = addr
    self.__prev_comm: str = prev_comm
    self.__curr_trace = list()
    self.__traces = list()
    self.__errors = list()
    self.__state = IMUTrace._State.wait_for_irq_handler_entry

  @property
  def traces(self):
    return self.__traces

  @property
  def errors(self):
    return self.__errors

  def process(self, e: trace_event) -> bool:
    if e.event == "irq_handler_entry" and e.content.irq == self.__irq:
      if self.__state != IMUTrace._State.wait_for_irq_handler_entry:
        print("Error: unexpected accelerometer irq_handler_entry")
        print(f"  {e}")
        self.__errors.append((e, self.__curr_trace))
        self.__clear()
      if len(self.__curr_trace) != 0:
        print("Error: accelerometer trace should be empty")
        print(f"  {e}")
        self.__errors.append((e, self.__curr_trace))
        self.__clear()
      self.__curr_trace.append(e)
      self.__state = IMUTrace._State.wait_for_i2c_reply
      return True

    if e.event == "i2c_reply" and e.content.addr == self.__addr:
      if self.__state != IMUTrace._State.wait_for_i2c_reply:
        print("Error: unexpected accelerometer i2c_reply")
        print(f"  {e}")
        self.__errors.append((e, self.__curr_trace))
        self.__clear()
        return False
      self.__curr_trace.append(e)
      self.__state = IMUTrace._State.wait_for_sched_switch_out
      return True

    # elif self.__state == AccelTrace._State.wait_for_i2c_result:
    #   if e.event == "i2c_result":
    #     self.__curr_trace.append(e)
    #     self.__finalize()
      # else:
      #   print("Error: accelerometer i2c_result missing")
      #   print(f"  {e}")
      #   self.__clear()
      # self.__state = AccelTrace._State.wait_for_irq_handler_entry
    if self.__state == IMUTrace._State.wait_for_sched_switch_out:
      if e.event == "sched_switch" and e.content.prev_comm == self.__prev_comm:
        self.__curr_trace.append(e)
        self.__finalize()
        self.__state = IMUTrace._State.wait_for_irq_handler_entry
        return True

    if self.__state != IMUTrace._State.wait_for_irq_handler_entry:
      # capture range events
      self.__curr_trace.append(e)
    return True

  def __clear(self):
    self.__curr_trace = list()
  def __finalize(self):
    trace = self.__curr_trace
    self.__clear()

    if len(trace) < 2:
      print("Error: accelerometer trace too short")
      for e in trace:
        print(f"  {e}")
      return

    print(f"Accelerometer trace completed: {len(trace)} events")
    print(f"  {trace[0]}")
    for i in range(1, len(trace) - 1):
      print(f"  {trace[i]}")
    print(f"  {trace[-1]}")

    self.__traces.append(trace)

def main():
  parser = argparse.ArgumentParser(description="")
  parser.add_argument("-i", "--input", help="", required=True)
  parser.add_argument("-e", "--errors", help="", required=False)
  parser.add_argument("-o", "--output", help="", required=False)
  args = parser.parse_args()

  # groups = defaultdict(list)

  trace_processors = {
    "acc": IMUTrace(irq= 261, addr="0x019", prev_comm="irq/261-acceler"),
    "gyr": IMUTrace(irq= 262, addr="0x069", prev_comm="irq/262-gyrosco"),
    "i2c_err" : [],
    "cam_writes_0x18" : [],
    "cam_writes_0x10" : [],
  }

  # try and pair up acc and gyr reads to plot their traces
  # irq_handler_entry   [0]: 261 accelerometer
  # sched_switch        [3]: >> irq/262-gyrosco
  # i2c_reply           [3]: i2c-2 0x069 [02-00-f4-ff-08-00]
  # i2c_result          [3]: i2c-2 2
  for e in parse_trace_and_events(Path(args.input), Path(args.errors)):
    for k in ["acc", "gyr"]:
      trace_processors[k].process(e)
    if e.event == "i2c_result" and e.content.ret < 0:
      trace_processors["i2c_err"].append(e)
    if e.event == "i2c_write" and e.content.addr == "0x018":
      trace_processors["cam_writes_0x18"].append(e)
    if e.event == "i2c_write" and e.content.addr == "0x010":
      trace_processors["cam_writes_0x10"].append(e)
  # try:
  #   while True:
  #     e = next(gen)
  #     if e.event == "irq_handler_entry" and e.content.irq == 261:
  #         if groups["acc"]:
  #           print("Error: accelerometer trace should be empty")
  #           print(e)
  #           break
  #         groups["acc"].append(e)
  #     elif e.event == "i2c_reply" and e.content.addr == "0x019":
  #         # print("acc read end")
  #         pass
  # except:
  #   pass

  if args.output:
    chrome_trace = {
      "traceEvents": [],
      "displayTimeUnit": "ms",
    }

    for k in ["acc", "gyr"]:
      for trace in trace_processors[k].traces:
        beg = trace[0]
        end = trace[-1]
        chrome_trace["traceEvents"].append({
          "name": k, "cat": "IMU", "ph": "B", "pid": 0, "tid": f"0_{k}{end.cpu}", "ts": beg.timestamp * 1e3
        })
        chrome_trace["traceEvents"].append({
          "name": k, "cat": "IMU", "ph": "E", "pid": 0, "tid": f"0_{k}{end.cpu}", "ts": end.timestamp * 1e3
        })
    for e in trace_processors["i2c_err"]:
        chrome_trace["traceEvents"].append({
         "name": "i2c_err", "ph": "i", "ts": e.timestamp * 1e3, "pid": 0, "tid": "1_i2c_err", "s": "t"
        })
    for k in ["acc", "gyr"]:
      for e, trace in trace_processors[k].errors:
        chrome_trace["traceEvents"].append({
         "name": f"{k}_err", "ph": "i", "ts": e.timestamp * 1e3, "pid": 0, "tid": f"2_{k}_err_next", "s": "t"
        })
        if len(trace) >= 2:
          beg = trace[0]
          end = trace[-1]
          chrome_trace["traceEvents"].append({
            "name": f"{k}_err", "cat": "IMU", "ph": "B", "pid": 0, "tid": f"3_{k}_err", "ts": beg.timestamp * 1e3
          })
          chrome_trace["traceEvents"].append({
            "name": f"{k}_err", "cat": "IMU", "ph": "E", "pid": 0, "tid": f"3_{k}_err", "ts": end.timestamp * 1e3
          })
    for e in trace_processors["cam_writes_0x18"]:
        chrome_trace["traceEvents"].append({
         "name": "cam_write_0x18", "ph": "i", "ts": e.timestamp * 1e3, "pid": 0, "tid": "4_cam_writes_0x18", "s": "t"
        })
    for e in trace_processors["cam_writes_0x10"]:
        chrome_trace["traceEvents"].append({
         "name": "cam_write_0x10", "ph": "i", "ts": e.timestamp * 1e3, "pid": 0, "tid": "4_cam_writes_0x10", "s": "t"
        })
    with open(args.output, "w") as ofs:
      json.dump(chrome_trace, ofs, indent=2)


# {
#   "traceEvents": [
#     {"name": "Asub", "cat": "PERF", "ph": "B", "pid": 22630, "tid": 22630, "ts": 829},
#     {"name": "Asub", "cat": "PERF", "ph": "E", "pid": 22630, "tid": 22630, "ts": 833}
#   ],
#   "displayTimeUnit": "ns",
#   "systemTraceEvents": "SystemTraceData",
#   "otherData": {
#     "version": "My Application v1.0"
#   },
#   "stackFrames": {...}
#   "samples": [...],
# }

# Letter	Kernel state	Macro(s)	Meaning
# R	Running	TASK_RUNNING	Runnable / preempted
# S	Sleeping	TASK_INTERRUPTIBLE	Interruptible sleep
# D	Disk sleep	TASK_UNINTERRUPTIBLE	Uninterruptible sleep (often I/O)
# T	Stopped	__TASK_STOPPED	Job control stop
# t	Traced	__TASK_TRACED	Traced by debugger
# X	Dead	EXIT_DEAD	Dead (shouldn’t really appear)
# Z	Zombie	EXIT_ZOMBIE	Zombie
# P	Parked	TASK_PARKED	Parked kernel thread
# I	Idle	TASK_IDLE	Idle task (newer kernels)

if __name__ == "__main__":
  main()