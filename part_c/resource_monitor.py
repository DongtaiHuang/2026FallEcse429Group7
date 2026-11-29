"""Sample a server process and system resources into a timestamped CSV."""

import argparse
import csv
import json
import math
import platform
import sys
import time
from datetime import datetime
from pathlib import Path

import psutil


def timestamp():
    return datetime.now().astimezone().isoformat(timespec="microseconds")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--interval", type=float, default=0.1)
    parser.add_argument("--duration", type=float)
    args = parser.parse_args()

    for label, value in (("interval", args.interval), ("duration", args.duration)):
        if value is not None and (not math.isfinite(value) or value <= 0):
            parser.error(f"--{label} must be a positive finite number")

    metadata_path = args.output.with_suffix(".metadata.json")
    if args.output.exists() or metadata_path.exists():
        parser.error("Output already exists; choose a new --output filename")

    try:
        process = psutil.Process(args.pid)
        logical_cpus = psutil.cpu_count() or 1

        metadata = {
            "started_at": timestamp(),
            "pid": process.pid,
            "process_name": process.name(),
            "process_created_at_epoch": process.create_time(),
            "command": process.cmdline(),
            "os": platform.platform(),
            "processor": platform.processor(),
            "python": platform.python_version(),
            "psutil": psutil.__version__,
            "logical_cpus": logical_cpus,
            "total_ram_mib": psutil.virtual_memory().total / 1048576,
            "requested_interval_seconds": args.interval,
            "cpu_definition": (
                "100% one core; machine percent divides by logical CPUs"
            ),
            "memory_definition": (
                "RSS is process physical memory, not Java heap size"
            ),
        }

        args.output.parent.mkdir(parents=True, exist_ok=True)
        with metadata_path.open("x", encoding="utf-8") as handle:
            json.dump(metadata, handle, indent=2)

        fields = [
            "interval_start",
            "interval_end",
            "interval_seconds",
            "pid",
            "process_cpu_percent_one_core",
            "process_cpu_percent_machine",
            "system_cpu_percent",
            "process_rss_mib",
            "system_available_mib",
            "system_free_mib",
        ]

        count = 0
        with args.output.open("x", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            handle.flush()

            previous_cpu = process.cpu_times()
            previous_time = time.perf_counter()
            previous_stamp = timestamp()
            psutil.cpu_percent(interval=None)
            start = previous_time

            print(f"Monitoring PID {args.pid}: {process.name()}", flush=True)
            print(
                f"CSV: {args.output} | Interval: {args.interval}s",
                flush=True,
            )
            print(
                "Press Ctrl+C in THIS terminal to stop monitoring.",
                flush=True,
            )

            try:
                while True:
                    delay = args.interval
                    if args.duration is not None:
                        remaining = args.duration - (
                            time.perf_counter() - start
                        )
                        if remaining <= 0:
                            break
                        delay = min(delay, remaining)

                    time.sleep(delay)

                    if not process.is_running():
                        raise RuntimeError(
                            "Target process exited; monitoring stopped"
                        )

                    current_cpu = process.cpu_times()
                    current_time = time.perf_counter()
                    current_stamp = timestamp()
                    elapsed = current_time - previous_time

                    cpu_seconds = (
                        current_cpu.user
                        + current_cpu.system
                        - previous_cpu.user
                        - previous_cpu.system
                    )
                    cpu_percent = max(0.0, cpu_seconds) / elapsed * 100

                    rss = process.memory_info().rss
                    memory = psutil.virtual_memory()

                    writer.writerow({
                        "interval_start": previous_stamp,
                        "interval_end": current_stamp,
                        "interval_seconds": elapsed,
                        "pid": args.pid,
                        "process_cpu_percent_one_core": cpu_percent,
                        "process_cpu_percent_machine": (
                            cpu_percent / logical_cpus
                        ),
                        "system_cpu_percent": psutil.cpu_percent(
                            interval=None
                        ),
                        "process_rss_mib": rss / 1048576,
                        "system_available_mib": memory.available / 1048576,
                        "system_free_mib": memory.free / 1048576,
                    })
                    handle.flush()
                    count += 1

                    previous_cpu = current_cpu
                    previous_time = current_time
                    previous_stamp = current_stamp

            except KeyboardInterrupt:
                print("\nMonitoring stopped by user.")

        print(f"Saved {count} samples to {args.output}")
        return 0

    except (psutil.Error, OSError, RuntimeError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())