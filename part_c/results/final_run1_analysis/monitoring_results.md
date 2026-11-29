# Dynamic resource monitoring results

Performance input: `final_run1.csv`. Resource input: `final_run1_resources.csv`.

- Run ID: `42a4ad218c`; server PID: `13568`.
- Phases: 105; successful measured operations: 579,000; failed: 0; cleanup errors: 0.
- Resource records: 103,293; mean interval: 0.021545 seconds.
- Resource capture: 2026-11-28T23:24:57.494133-05:00 to 2026-11-29T00:02:02.925202-05:00.
- CPU phases flagged limited/missing: 11; missing CPU phases: 0.

## Method

The monitor observes the Java server process while the performance client runs on the same computer. Match timezone-aware timestamps to the timed request loop only. Setup, warm-up, cleanup and idle samples are excluded from phase summaries.

CPU: retain sampling intervals entirely inside each phase. Calculate a duration-weighted mean over these retained intervals. This estimates utilization in the sampled interior of the phase; it is not an exact measurement of the full phase. Boundary intervals are excluded to avoid mixing setup/cleanup activity. Coverage is retained wall-clock interval duration divided by phase duration. CPU values are weighted using the monitor's monotonic interval_seconds.

Server CPU charts use process_cpu_percent_machine, normalized by logical CPU count: 100% means the total machine capacity. The unnormalized one-core percentage is also exported; it can exceed 100% for a multithreaded process. System CPU includes the client, monitor and other programs.

Memory: take snapshots whose interval_end lies inside the phase and calculate their arithmetic mean, minimum and maximum. RSS is server physical memory, not Java heap usage. Available/free memory is system-wide and can change because of other applications. Snapshot extrema are observed extrema, not guaranteed true peaks.

Aggregate the phase means with equal weight across repeats for each operation/workload. Error bars show sample standard deviation across repeats, not confidence intervals. Limited estimates remain included and are marked with hollow points. Missing values stay blank in CSVs and are never replaced with zero. Valid repeat counts are exported for every metric.

A CPU phase is flagged limited when it has fewer than 5 complete samples or less than 80% time coverage. A memory phase is flagged limited when it has fewer than 5 snapshots. These are transparent reporting heuristics, not assignment requirements or statistical guarantees.

## Interpretation limits

Workload is the number of requested operations, not a constant resident Todo population. CREATE grows the population; DELETE reduces it. The server stays running between phases, so workload, JVM warm-up, garbage collection and experiment order may be confounded. RSS growth alone does not establish a memory leak. This run does not measure concurrent clients or individual request latency percentiles. Monitoring overhead was not separately quantified.

## Limited CPU phases

| Operation | Objects | Repeat | Complete samples | Coverage |
|---|---:|---:|---:|---:|
| create | 100 | 4 | 4 | 88.9% |
| update | 100 | 1 | 3 | 75.3% |
| update | 100 | 2 | 3 | 73.8% |
| update | 100 | 3 | 3 | 66.0% |
| update | 100 | 4 | 4 | 80.5% |
| update | 100 | 5 | 4 | 90.8% |
| delete | 100 | 1 | 2 | 61.5% |
| delete | 100 | 2 | 3 | 86.0% |
| delete | 100 | 3 | 3 | 88.8% |
| delete | 100 | 4 | 2 | 59.8% |
| delete | 100 | 5 | 2 | 60.0% |

## Files

- resource_phase_summary.csv: each timed phase and its resource statistics/quality flags.
- resource_workload_summary.csv: repeat means, standard deviations and valid counts.
- cpu_vs_workload.png: normalized Java server CPU.
- rss_vs_workload.png: Java server physical memory.
- available_memory_vs_workload.png: system available memory.
- system_cpu_vs_workload.png: whole-machine CPU.

Keep the original performance/resource CSVs and resource metadata JSON with the submitted repository. The metadata JSON records the environment and process command. Review the results together with experiment order before drawing performance or maintainability conclusions.
