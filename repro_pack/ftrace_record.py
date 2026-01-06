#!/usr/bin/env python3

import argparse
import os
import select
import struct
import time

# echo | sudo tee /tracing/trace && sudo ~/workspace/script_zoo/ftrace/ftrace_record.py -o thermal_trace_$(date +%Y%m%d_%H%M%S).bin

TRACE_PIPE = "/sys/kernel/debug/tracing/trace_pipe"
READ_SIZE = 8192
# READ_SIZE = 1024*4

def main():
  parser = argparse.ArgumentParser(description="")
  parser.add_argument("-o", "--output", help="", required=True)
  args = parser.parse_args()

  tp_fd = os.open(TRACE_PIPE, os.O_RDONLY | os.O_NONBLOCK)
  out_fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)

  ep = select.epoll()
  ep.register(tp_fd, select.EPOLLIN)

  buf = b""
  count = 0
  t_prev = time.time()

  def _print_progress():
    nonlocal t_prev
    t_now = time.time()
    if (t_now - t_prev) > 5.0:
      print(f"{count} events")
      t_prev = t_now

  try:
    while True:
      for fd, ev in ep.poll():
        if not (ev & select.EPOLLIN):
          continue
        while True:
          try:
            chunk = os.read(tp_fd, READ_SIZE)
            if not chunk:
              break
            buf += chunk
          except BlockingIOError:
            break

        while True:
          nl = buf.find(b"\n")
          if nl < 0:
            break

          line = buf[:nl]
          buf = buf[nl + 1:]

          if b"LOST" in line or b"lost " in line:
            print(
              f"[trace_pipe WARNING] event loss detected: "
              f"{line.decode(errors='replace')}"
            )

          os.write(out_fd, struct.pack("<I", len(line)))
          if line:
            os.write(out_fd, line)
            count += 1
            _print_progress()


  except KeyboardInterrupt as e:
    print(f"Clean exit")
  except Exception as e:
    print(f"{e}")
  finally:
    ep.close()
    os.close(tp_fd)
    os.close(out_fd)

if __name__ == "__main__":
  main()