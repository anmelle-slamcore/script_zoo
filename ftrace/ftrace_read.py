#!/usr/bin/env python3

import argparse
from collections import namedtuple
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
    content = tokens[2]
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
  parser.add_argument("-o", "--output", help="", required=True)
  args = parser.parse_args()

  ofs = open(f"{args.output}", "w")

  for line in parse_trace(args.input):
    try:
      if "LOST" in line:
        print(line)
        continue

      evt = trace_event.parse(line)
      if evt is not None:
        ofs.write(f"{evt}\n")

    except Exception as e:
      print("Error at line:")
      print(line)
      print(e)
      break

if __name__ == "__main__":
  main()