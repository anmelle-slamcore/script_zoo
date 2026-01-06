#!/usr/bin/env python3

import argparse
import csv
import pandas as pd
import matplotlib.pyplot as plt

def parse_events(events_file, *, t0_ns, t_start_s, t_end_s):
    event_times_sec = []
    if events_file:
        with open(events_file, "r") as f:
            csv_reader = csv.reader(f)
            next(csv_reader)
            event_ns = [int(row[0]) for row in csv_reader]
            for ts in event_ns:
              t = (ts - t0_ns) * 1e-09
              if t < t_start_s:
                  continue
              if t > t_end_s:
                  break
              event_times_sec.append(t)
    return event_times_sec


def main():
    parser = argparse.ArgumentParser(description="Plot CSV metrics vs timestamp")
    parser.add_argument(
        "-i","--input",
        nargs="+",
        required=True,
        help="",
    )
    parser.add_argument(
        "--start",
        type=float,
        default=None,
        help="Start time in seconds (relative to first timestamp)",
    )
    parser.add_argument(
        "--end",
        type=float,
        default=None,
        help="End time in seconds (relative to first timestamp)",
    )
    parser.add_argument(
        "-e","--events",
        help="Text file with event timestamps (ns, one per line)",
    )
    parser.add_argument(
        "--event-label",
        default="i2c error",
        help="Label for event markers in legend",
    )
    parser.add_argument(
        "-t","--title",
        required=False,
        default="",
        help="Title",
    )

    args = parser.parse_args()

    data = []
    t0_ns = None

    for entry in args.input:
        files, metrics = entry.split(":")
        df = pd.concat([pd.read_csv(f) for f in files.split(",") if f], ignore_index=True)
        if df.shape[1] < 2:
            raise ValueError("CSV must have at least one timestamp column and one metric")
        ts_col = df.columns[0]
        t_ns = df[ts_col].iloc[0]
        t0_ns = min(t0_ns,t_ns) if t0_ns is not None else t_ns

        df = df.sort_values(by=ts_col, ascending=True)
        df = df.iloc[1:]

        groups = []
        for metric_group in metrics.split("|"):
            group = metric_group.split(",")
            if group:
                groups.append([g for g in group if g])
        if not groups:
            continue

        data.append({
            "df": df,
            "groups": groups,
        })

    t_start = None
    t_end = None

    for entry in data:
        t_sec = (entry["df"][ts_col] - t0_ns) * 1e-09
        mask = pd.Series(True, index=entry["df"].index)
        if args.start is not None:
            mask &= t_sec >= args.start
        if args.end is not None:
            mask &= t_sec <= args.end
        df = df.loc[mask]
        t_sec = t_sec.loc[mask]
        t_start = min(t_start,t_sec.iloc[0]) if t_start is not None else t_sec.iloc[0]
        t_end = min(t_end,t_sec.iloc[-1]) if t_end is not None else t_sec.iloc[-1]
        entry["t_sec"] = t_sec

    data = [x for x in data if not x["df"].empty]

    num_figs = 0
    for entry in data:
        num_figs += len(entry["groups"])

    event_times_sec = parse_events(args.events, t0_ns=t0_ns, t_start_s=t_start, t_end_s=t_end)

    fig, axes = plt.subplots(num_figs, 1, sharex=True)
    if num_figs == 1:
        axes = [axes]

    curr_fig = 0
    for entry in data:
        df = entry["df"]
        t_sec = entry["t_sec"]
        for group in entry["groups"]:
            ax = axes[curr_fig]
            for metric in group:
                if metric not in df.columns:
                    raise ValueError(f"Metric '{metric}' not found in CSV columns")
                ax.plot(t_sec, df[metric], label=metric)
            if event_times_sec:
                for i, et in enumerate(event_times_sec):
                    ax.axvline(
                        et,
                        linestyle="--",
                        alpha=0.6,
                        color='b',
                        label=args.event_label if i == 0 else None,
                    )
            ax.legend()
            ax.grid(True)
            curr_fig += 1

    axes[-1].set_xlabel("time (seconds)")

    # plt.tight_layout()
    plt.get_current_fig_manager().resize(1920,1200)
    plt.suptitle(args.title)
    plt.show()


if __name__ == "__main__":
    main()
