#!/usr/bin/env python3

import argparse
import csv
from jtop import jtop
import time

def main():
    parser = argparse.ArgumentParser(description="")
    parser.add_argument("-o", "--output", help="", required=True)
    parser.add_argument("-t", "--interval", help="", required=False, type=float, default=1.0)
    args = parser.parse_args()

    ofs = open(args.output, 'w')
    writer = csv.writer(ofs)

    header = ["t_ns"]
    for idx in range(0, 6):
        header.append(f"cpu{idx}_freq_min")
        header.append(f"cpu{idx}_freq_max")
        header.append(f"cpu{idx}_freq_cur")
        header.append(f"cpu{idx}_idle_wfi")
        header.append(f"cpu{idx}_user")
        header.append(f"cpu{idx}_nice")
        header.append(f"cpu{idx}_system")
        header.append(f"cpu{idx}_idle")

    header = header + [
        "cpu_tot_user",
        "cpu_tot_nice",
        "cpu_tot_system",
        "cpu_tot_idle",
        "gpu_load",
        "gpu_freq_min",
        "gpu_freq_max",
        "gpu_freq_cur",
        "temp_cpu",
        "temp_gpu",
        "temp_soc0",
        "temp_soc1",
        "temp_soc2",
        "temp_tj",
    ]

    writer.writerow(header)

    print("CTRL+C to exit")
    with jtop(interval=float(args.interval)) as jetson:
        try:
          while jetson.ok():
              data = [time.time()]
              for idx, cpu in enumerate(jetson.cpu['cpu']):
                  data.append(cpu['freq']['min'])
                  data.append(cpu['freq']['max'])
                  data.append(cpu['freq']['cur'])
                  data.append(cpu['idle_state']['WFI'])
                  data.append(cpu['user'])
                  data.append(cpu['nice'])
                  data.append(cpu['system'])
                  data.append(cpu['idle'])
              tot = jetson.cpu['total']
              data.append(tot['user'])
              data.append(tot['nice'])
              data.append(tot['system'])
              data.append(tot['idle'])

              gpu = jetson.gpu['gpu']
              data.append(gpu['status']['load'])
              data.append(gpu['freq']['min'])
              data.append(gpu['freq']['max'])
              data.append(gpu['freq']['cur'])
              temp = jetson.temperature

              data.append(temp['cpu']['temp'])
              data.append(temp['gpu']['temp'])
              data.append(temp['soc0']['temp'])
              data.append(temp['soc1']['temp'])
              data.append(temp['soc2']['temp'])
              data.append(temp['tj']['temp'])
              writer.writerow(data)
        except KeyboardInterrupt:
            pass
        finally:
            print("Exiting.")



if __name__ == "__main__":
    main()