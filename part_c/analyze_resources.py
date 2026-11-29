"""Match resource samples to performance phases and produce CSV summaries/charts.

Run from the repository root. Input CSV files are read without modification.
CPU statistics use only complete sampling intervals inside each timed phase.
Memory statistics use snapshots whose interval_end falls inside the phase.
"""

import argparse
import csv
import math
from bisect import bisect_left, bisect_right
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from statistics import mean, stdev


CPU_FIELDS = (
    "process_cpu_percent_one_core",
    "process_cpu_percent_machine",
    "system_cpu_percent",
)
MEMORY_FIELDS = (
    "process_rss_mib",
    "system_available_mib",
    "system_free_mib",
)
OPERATIONS = ("create", "update", "delete")


def read_csv(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if not rows:
        raise ValueError(f"No data rows: {path}")
    return rows


def parse_timestamp(value):
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        raise ValueError("Timestamps must include a UTC offset")
    return stamp


def number(value):
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"Non-finite input: {value}")
    return result


def prepare_samples(rows):
    if len({row["pid"] for row in rows}) != 1:
        raise ValueError("Resource CSV must contain exactly one server PID")
    samples = []
    for row in rows:
        sample = {
            "start": parse_timestamp(row["interval_start"]),
            "end": parse_timestamp(row["interval_end"]),
            "seconds": number(row["interval_seconds"]),
        }
        for field in CPU_FIELDS + MEMORY_FIELDS:
            sample[field] = number(row[field])
            if sample[field] < 0:
                raise ValueError(f"Negative resource value: {field}")
        if sample["end"] <= sample["start"] or sample["seconds"] <= 0:
            raise ValueError("Resource intervals must have positive duration")
        if samples and sample["start"] < samples[-1]["end"]:
            raise ValueError("Resource intervals overlap or are out of order")
        samples.append(sample)
    return samples


def summarize_phase(row, samples, starts, ends):
    start = parse_timestamp(row["phase_start"])
    end = parse_timestamp(row["phase_end"])
    duration = (end - start).total_seconds()
    if duration <= 0:
        raise ValueError("Phase must have positive duration")
    # Exclude CPU intervals straddling setup/cleanup or another phase.
    low = bisect_left(starts, start)
    high = bisect_right(ends, end)
    cpu = samples[low:high] if high > low else []
    # Memory is a point observation at the end of a sampling interval.
    memory = samples[bisect_left(ends, start):bisect_right(ends, end)]
    sampled_seconds = sum(item["seconds"] for item in cpu)
    covered_seconds = sum((item["end"] - item["start"]).total_seconds() for item in cpu)
    coverage = covered_seconds / duration
    result = dict(row)
    result.update(
        phase_duration_from_timestamps_seconds=duration,
        cpu_sample_count=len(cpu),
        cpu_sampled_seconds=sampled_seconds,
        cpu_coverage_percent=100 * coverage,
        memory_sample_count=len(memory),
        monitoring_covers_phase=int(starts[0] <= start and ends[-1] >= end),
    )
    # These are reporting flags, not course requirements or confidence bounds.
    # Keep limited estimates in the export and plots; never replace missing data by zero.
    result["cpu_sampling_status"] = (
        "missing" if not cpu else
        "limited" if len(cpu) < 5 or coverage < 0.80 else "ok"
    )
    result["memory_sampling_status"] = (
        "missing" if not memory else "limited" if len(memory) < 5 else "ok"
    )
    for field in CPU_FIELDS:
        result[f"{field}_mean"] = (
            sum(item[field] * item["seconds"] for item in cpu) / sampled_seconds
            if cpu else None
        )
    for field in MEMORY_FIELDS:
        values = [item[field] for item in memory]
        result[f"{field}_mean"] = mean(values) if values else None
        result[f"{field}_min"] = min(values) if values else None
        result[f"{field}_max"] = max(values) if values else None
    return result


def aggregate(phases):
    groups = defaultdict(list)
    for row in phases:
        groups[(row["operation"], int(row["object_count"]))].append(row)
    metrics = [f"{field}_mean" for field in CPU_FIELDS + MEMORY_FIELDS]
    results = []
    for (operation, size), rows in sorted(groups.items()):
        result = {
            "operation": operation,
            "object_count": size,
            "phase_count": len(rows),
            "cpu_limited_phases": sum(row["cpu_sampling_status"] == "limited" for row in rows),
            "cpu_missing_phases": sum(row["cpu_sampling_status"] == "missing" for row in rows),
            "memory_limited_phases": sum(row["memory_sampling_status"] == "limited" for row in rows),
            "memory_missing_phases": sum(row["memory_sampling_status"] == "missing" for row in rows),
            "min_cpu_sample_count": min(row["cpu_sample_count"] for row in rows),
            "min_cpu_coverage_percent": min(row["cpu_coverage_percent"] for row in rows),
        }
        for metric in metrics:
            values = [row[metric] for row in rows if row[metric] is not None]
            result[f"{metric}_n"] = len(values)
            result[f"{metric}_across_repeats"] = mean(values) if values else None
            result[f"{metric}_sd_across_repeats"] = stdev(values) if len(values) > 1 else None
        results.append(result)
    return results


def write_csv(path, rows):
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def make_charts(summary, output):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FixedLocator, FuncFormatter, NullLocator

    charts = (
        ("process_cpu_percent_machine_mean", "Server CPU utilization", "CPU (% of total machine capacity)", "cpu_vs_workload.png", "cpu"),
        ("process_rss_mib_mean", "Server physical memory (RSS)", "RSS (MiB)", "rss_vs_workload.png", "memory"),
        ("system_available_mib_mean", "System available memory", "Available memory (MiB)", "available_memory_vs_workload.png", "memory"),
        ("system_cpu_percent_mean", "System CPU utilization", "CPU (% of total machine capacity)", "system_cpu_vs_workload.png", "cpu"),
    )
    colors = {"create": "#2563eb", "update": "#d97706", "delete": "#059669"}
    sizes = sorted({row["object_count"] for row in summary})
    for metric, title, ylabel, filename, kind in charts:
        fig, ax = plt.subplots(figsize=(10, 5.8))
        limited = False
        for operation in OPERATIONS:
            rows = sorted((row for row in summary if row["operation"] == operation), key=lambda row: row["object_count"])
            if not rows:
                continue
            xs = [row["object_count"] for row in rows]
            ys = [row[f"{metric}_across_repeats"] if row[f"{metric}_across_repeats"] is not None else math.nan for row in rows]
            ax.plot(xs, ys, color=colors[operation], label=operation.upper(), linewidth=1.8)
            for row, x, y in zip(rows, xs, ys):
                if not math.isfinite(y):
                    continue
                flag = row[f"{kind}_limited_phases"] > 0 or row[f"{kind}_missing_phases"] > 0
                limited |= flag
                sd = row[f"{metric}_sd_across_repeats"]
                ax.errorbar(x, y, yerr=sd, fmt="o", color=colors[operation],
                            markerfacecolor="white" if flag else colors[operation],
                            markersize=6, capsize=3)
        ax.set_xscale("log")
        ax.xaxis.set_major_locator(FixedLocator(sizes))
        ax.xaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:,.0f}"))
        ax.xaxis.set_minor_locator(NullLocator())
        ax.set_xlabel("Requested Todo operations per phase (log scale)")
        ax.set_ylabel(ylabel)
        ax.set_title(title + " vs workload", fontsize=14, pad=12)
        ax.set_ylim(bottom=0)
        ax.grid(axis="y", alpha=0.22)
        ax.legend(frameon=False)
        note = "Points: equal-weight mean of phase means. Error bars: sample SD across repeats."
        if limited:
            note += "\nHollow points: one or more repeats have limited/missing samples; see CSV."
        fig.text(0.10, 0.035, note, fontsize=9, color="#475569")
        fig.tight_layout(rect=(0, 0.10, 1, 1))
        fig.savefig(output / filename, dpi=200, facecolor="white")
        plt.close(fig)


def write_notes(output, performance, resource_rows, samples, phases, perf_path, res_path):
    limited = [row for row in phases if row["cpu_sampling_status"] != "ok"]
    missing = sum(row["cpu_sampling_status"] == "missing" for row in phases)
    failed = sum(int(row["failed_operations"]) for row in performance)
    cleanup = sum(int(row["cleanup_errors"]) for row in performance)
    success = sum(int(row["successful_operations"]) for row in performance)
    lines = [
        "# Dynamic resource monitoring results", "",
        f"Performance input: `{Path(perf_path).name}`. Resource input: `{Path(res_path).name}`.", "",
        f"- Run ID: `{performance[0]['run_id']}`; server PID: `{resource_rows[0]['pid']}`.",
        f"- Phases: {len(performance)}; successful measured operations: {success:,}; failed: {failed}; cleanup errors: {cleanup}.",
        f"- Resource records: {len(samples):,}; mean interval: {mean(item['seconds'] for item in samples):.6f} seconds.",
        f"- Resource capture: {samples[0]['start'].isoformat()} to {samples[-1]['end'].isoformat()}.",
        f"- CPU phases flagged limited/missing: {len(limited)}; missing CPU phases: {missing}.", "",
        "## Method", "",
        "The monitor observes the Java server process while the performance client runs on the same computer. Match timezone-aware timestamps to the timed request loop only. Setup, warm-up, cleanup and idle samples are excluded from phase summaries.", "",
        "CPU: retain sampling intervals entirely inside each phase. Calculate a duration-weighted mean over these retained intervals. This estimates utilization in the sampled interior of the phase; it is not an exact measurement of the full phase. Boundary intervals are excluded to avoid mixing setup/cleanup activity. Coverage is retained wall-clock interval duration divided by phase duration. CPU values are weighted using the monitor's monotonic interval_seconds.", "",
        "Server CPU charts use process_cpu_percent_machine, normalized by logical CPU count: 100% means the total machine capacity. The unnormalized one-core percentage is also exported; it can exceed 100% for a multithreaded process. System CPU includes the client, monitor and other programs.", "",
        "Memory: take snapshots whose interval_end lies inside the phase and calculate their arithmetic mean, minimum and maximum. RSS is server physical memory, not Java heap usage. Available/free memory is system-wide and can change because of other applications. Snapshot extrema are observed extrema, not guaranteed true peaks.", "",
        "Aggregate the phase means with equal weight across repeats for each operation/workload. Error bars show sample standard deviation across repeats, not confidence intervals. Limited estimates remain included and are marked with hollow points. Missing values stay blank in CSVs and are never replaced with zero. Valid repeat counts are exported for every metric.", "",
        "A CPU phase is flagged limited when it has fewer than 5 complete samples or less than 80% time coverage. A memory phase is flagged limited when it has fewer than 5 snapshots. These are transparent reporting heuristics, not assignment requirements or statistical guarantees.", "",
        "## Interpretation limits", "",
        "Workload is the number of requested operations, not a constant resident Todo population. CREATE grows the population; DELETE reduces it. The server stays running between phases, so workload, JVM warm-up, garbage collection and experiment order may be confounded. RSS growth alone does not establish a memory leak. This run does not measure concurrent clients or individual request latency percentiles. Monitoring overhead was not separately quantified.", "",
        "## Limited CPU phases", "",
        "| Operation | Objects | Repeat | Complete samples | Coverage |",
        "|---|---:|---:|---:|---:|",
    ]
    for row in limited:
        lines.append(f"| {row['operation']} | {row['object_count']} | {row['repeat']} | {row['cpu_sample_count']} | {row['cpu_coverage_percent']:.1f}% |")
    if not limited:
        lines.append("| None | | | | |")
    lines += ["", "## Files", "", "- resource_phase_summary.csv: each timed phase and its resource statistics/quality flags.", "- resource_workload_summary.csv: repeat means, standard deviations and valid counts.", "- cpu_vs_workload.png: normalized Java server CPU.", "- rss_vs_workload.png: Java server physical memory.", "- available_memory_vs_workload.png: system available memory.", "- system_cpu_vs_workload.png: whole-machine CPU.", "", "Keep the original performance/resource CSVs and resource metadata JSON with the submitted repository. The metadata JSON records the environment and process command. Review the results together with experiment order before drawing performance or maintainability conclusions."]
    (output / "monitoring_results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--performance", required=True)
    parser.add_argument("--resources", required=True)
    parser.add_argument("--output-dir", required=True, help="New, non-existing directory")
    args = parser.parse_args()
    output = Path(args.output_dir)
    try:
        if output.exists():
            raise ValueError(f"Output directory already exists: {output}")
        performance = read_csv(args.performance)
        resource_rows = read_csv(args.resources)
        if len({row["run_id"] for row in performance}) != 1:
            raise ValueError("Performance CSV must contain exactly one run ID")
        keys = [(row["operation"], row["object_count"], row["repeat"]) for row in performance]
        if len(keys) != len(set(keys)):
            raise ValueError("Duplicate operation/workload/repeat rows")
        for row in performance:
            if row["operation"] not in OPERATIONS or int(row["object_count"]) <= 0:
                raise ValueError("Invalid operation or workload")
            if int(row["successful_operations"]) + int(row["failed_operations"]) != int(row["object_count"]):
                raise ValueError("Operation counts do not match requested workload")
        samples = prepare_samples(resource_rows)
        starts = [item["start"] for item in samples]
        ends = [item["end"] for item in samples]
        phases = [summarize_phase(row, samples, starts, ends) for row in performance]
        if not all(row["monitoring_covers_phase"] for row in phases):
            raise ValueError("Monitoring does not cover every phase; check input files")
        if any(int(row["failed_operations"]) or int(row["cleanup_errors"]) for row in performance):
            raise ValueError("Performance/cleanup failures found; investigate before aggregating")
        summary = aggregate(phases)
        # Import plotting before creating outputs so a missing dependency fails cleanly.
        import matplotlib  # noqa: F401
        output.mkdir(parents=True, exist_ok=False)
        write_csv(output / "resource_phase_summary.csv", phases)
        write_csv(output / "resource_workload_summary.csv", summary)
        make_charts(summary, output)
        write_notes(output, performance, resource_rows, samples, phases, args.performance, args.resources)
        print(f"Analyzed {len(phases)} phases and {len(samples):,} resource records.")
        print(f"CPU phases flagged limited: {sum(row['cpu_sampling_status'] == 'limited' for row in phases)}")
        print(f"CPU phases missing samples: {sum(row['cpu_sampling_status'] == 'missing' for row in phases)}")
        print(f"Saved summaries, charts and methodology to: {output.resolve()}")
        return 0
    except (OSError, ValueError, KeyError, ImportError) as error:
        parser.exit(1, f"Error: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
