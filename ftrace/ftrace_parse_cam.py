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

class trace_event(namedtuple('trace_event', 'event timestamp task cpu flags content')):
  __slots__ = ()
  def __str__(self):
    return str(f"[{self.timestamp:.6f}] {self.event:{' '}{'<'}{20}}[{self.cpu}]: {self.content}")

  @classmethod
  def parse(cls, line):
    tokens = line.split(": ")
    evt = tokens[1].strip()
    content = tokens[2]#.split()
    common = tokens[0].split()

    return trace_event(
      event=evt,
      task=' '.join(str(common[i]) for i in range(0, len(common) - 3)),
      cpu=int(common[-3].removeprefix("[").removesuffix("]")),
      flags=common[-2],
      timestamp=float(common[-1]),
      content=content,
    )

def main():
  parser = argparse.ArgumentParser(description="")
  parser.add_argument("-i", "--input", help="", required=True)
  # parser.add_argument("-e", "--errors", help="", required=False)
  # parser.add_argument("-o", "--output", help="", required=True)
  args = parser.parse_args()

  # MAX_LINES_PER_FILE=999999999999999999999999999999999999
  # line_count = 0
  # file_count = 0
  # ofs = open(f"{args.output}.{file_count:08}", "w")

  def _h_capture_ivc(evt: trace_event, sub):
    tokens = evt.content.split()
    ch = tokens[2]
    sub[ch] += 1

  counters = {
    "capture_ivc_send": {
      "sub": defaultdict(int),
      "h": _h_capture_ivc,
    },
    "capture_ivc_recv": {
      "sub": defaultdict(int),
      "h": _h_capture_ivc,
    },
    "capture_ivc_notify": 0,
    "isp_task_submit": 0,
    "vi_task_submit": 0,
  }


  def _reset_counters():
    for k in counters.keys():
      if isinstance(counters[k], dict):
        for j in counters[k]["sub"]:
          if counters[k]["sub"][j] > 0:
            c = counters[k]["sub"][j]
            print(f"{k}:{j}: {c}")
        counters[k]["sub"] = defaultdict(int)
      else:
        if counters[k] > 0:
          print(f"{k}: {counters[k]}")
        counters[k] = 0

  time_base = None

  for line in parse_trace(args.input):
    try:
      if "LOST" in line:
        print(line)
        continue

      evt = trace_event.parse(line)
      if evt is None:
        continue
      if time_base is None:
        time_base = evt.timestamp
      if evt.event == "i2c_write":
        tokens = evt.content.split()
        addr="0x" + tokens[2].removeprefix("a=")
        data=tokens[5]
        if data == "[30-1a-20-58]":
          dt = evt.timestamp - time_base
          print(f"[{dt:.6f}]r {addr} STOP")
          _reset_counters()
        elif data == "[30-1a-29-5c]":
          dt = evt.timestamp - time_base
          print(f"[{dt:.6f}]r {addr} START")
          _reset_counters()
        elif data == "[30-0a-18-40]":
          if addr == "0x018":
            time_base = evt.timestamp
          dt = evt.timestamp - time_base
          print(f"[{dt:.6f}]r {addr} SET FRAME LEN")
      elif evt.event == "tegra_channel_set_stream":
        print(f"{evt}")
        _reset_counters()
      elif evt.event == "tegra_channel_set_power":
        print(f"{evt}")
        _reset_counters()
      elif evt.event == "clk_set_rate":
        tokens = evt.content.split()
        if tokens[0].strip() == "vi" or tokens[0].strip() == "isp":
          print(f"{evt}")
      elif evt.event in counters:
        if isinstance(counters[evt.event], dict):
          counters[evt.event]["h"](evt,  counters[evt.event]["sub"])
        else:
          counters[evt.event] += 1

    except Exception as e:
      print("Error at line:")
      print(line)
      print(e)
      break
  _reset_counters()

if __name__ == "__main__":
  main()