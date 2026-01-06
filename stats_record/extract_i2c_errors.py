#!/usr/bin/env python3

import argparse
import re
from datetime import datetime, timezone

# Example line:
# Dec 13 14:38:31 sc-aware-JQALB037 kernel: bmi088 2-0069: i2c read error: -121

ERROR_PATTERN = "i2c read error: -121"

# Timestamp regex: Dec 13 14:38:31
TIMESTAMP_RE = re.compile(r"^(?P<ts>\w{3} +\d{1,2} \d{2}:\d{2}:\d{2})")


def parse_timestamp_to_ns(ts_str, year=None):
    """
    Parse journal/syslog-style timestamp to nanoseconds since epoch.
    Assumes current year if year is not provided.
    """
    if year is None:
        year = datetime.now().year
    dt = datetime.strptime(f"{ts_str} {year}", "%b %d %H:%M:%S %Y")
    dt = dt.replace(tzinfo=timezone.utc)
    return float(dt.timestamp() )


def main():
    parser = argparse.ArgumentParser(
        description="Extract I2C read error timestamps from journal/syslog output"
    )
    parser.add_argument("file", help="Journal export text file")
    parser.add_argument(
        "--year",
        type=int,
        default=None,
        help="Year for the log entries (defaults to current year)",
    )
    parser.add_argument(
        "--out",
        help="Optional output file (one timestamp per line, ns)",
    )

    args = parser.parse_args()

    timestamps_ns = []

    with open(args.file, "r", errors="ignore") as f:
        for line in f:
            if ERROR_PATTERN not in line:
                continue

            m = TIMESTAMP_RE.match(line)
            if not m:
                continue

            ts_str = m.group("ts")
            try:
                ts_ns = parse_timestamp_to_ns(ts_str, year=args.year)
                timestamps_ns.append(ts_ns)
            except ValueError:
                continue

    if args.out:
        with open(args.out, "w") as f:
            for ts in timestamps_ns:
                f.write(f"{ts}\n")
    else:
        for ts in timestamps_ns:
            print(ts)


if __name__ == "__main__":
    main()
