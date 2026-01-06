#!/usr/bin/env python3

import argparse
from collections import namedtuple
import os
import select
import struct
from pathlib import Path


def main():
  parser = argparse.ArgumentParser(description="")
  parser.add_argument("-i", "--input", help="", required=True)
  parser.add_argument("-o", "--output", help="", required=True)
  args = parser.parse_args()

  evt = []
  for f in Path(args.input).iterdir():
    if not "i2c_errors" in str(f):
      continue
    with open(f) as ifs:
      for line in ifs:
        if line.startswith('#'):
          continue
        t, data = line.split(" ", 1)
        evt.append((float(t), data.strip().removeprefix(f"[{t}]").strip()))

  evt.sort(key=lambda x: x[0] )
  with open(args.output, "w") as ofs:
    for e in evt:
      ofs.write(f"{e[0]} {e[1]}\n")

if __name__ == "__main__":
  main()