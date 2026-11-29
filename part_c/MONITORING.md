# Part C: Dynamic Resource Monitoring

Contributor: Junye Yang (261080176)

## Files to keep

- `part_c/resource_monitor.py`: process/system resource collector.
- `part_c/analyze_resources.py`: timestamp matching, summary CSVs and charts.
- `part_c/monitoring_requirements.txt`: monitoring/plotting dependency versions.
- `part_c/results/final_run1.csv`: original performance results.
- `part_c/results/final_run1_resources.csv`: original resource samples.
- `part_c/results/final_run1_resources.metadata.json`: original environment/process metadata.
- `part_c/results/final_run1_analysis/`: derived results and methodology.

Run commands from the repository root using the existing virtual environment.

```bash
source /d/ECSE429/venv-todos/Scripts/activate
python -m pip install -r requirements.txt -r part_c/monitoring_requirements.txt
```

## Completed experiment

The performance CSV contains 105 unique phases: CREATE, UPDATE and DELETE at 100, 500, 1,000, 2,000, 5,000, 10,000 and 20,000 requested operations, with five repeats each. All 579,000 measured operations succeeded and all cleanup error counts are zero. These counts exclude setup, cleanup and warm-up requests.

Resource capture contains 103,293 records for server PID 13568, from 2026-11-28 23:24:57.494133 to 2026-11-29 00:02:02.925202, UTC-05:00. The requested sampling interval was 0.02 seconds; the observed mean was approximately 0.021545 seconds. Capture covers all timed phases, including the last phase ending at 00:00:00.436.

No timed phase is entirely missing CPU samples. Eleven phases at workload 100 have limited CPU sampling under the analyzer's reporting rule. Retain these flags when interpreting short phases; the sample count and coverage are exported.

## Reproduce analysis without rerunning the experiment

The supplied `final_run1_analysis` directory already contains the generated charts. To independently regenerate them, use a new output directory:

```bash
python -m part_c.analyze_resources --performance part_c/results/final_run1.csv --resources part_c/results/final_run1_resources.csv --output-dir part_c/results/final_run1_analysis_local
```

The output directory must not already exist. Inputs are read without modification. The output includes two summary CSVs, four PNG charts and `monitoring_results.md` explaining sampling, aggregation and limitations. CPU intervals crossing phase boundaries are excluded; missing values are never treated as zero.

## Collect another experiment if needed

Restart the Java API, find the new listening PID, and verify that it belongs to the expected JAR. A restarted process may have a different PID.

```bash
netstat -ano | findstr :4567
```

In terminal A, replace `SERVER_PID` with the actual numeric PID:

```bash
python -m part_c.resource_monitor --pid SERVER_PID --interval 0.02 --output part_c/results/final_run2_resources.csv
```

After the monitor reports that collection has started, run in terminal B with the same environment activated:

```bash
python -m part_c.performance_test --sizes 100,500,1000,2000,5000,10000,20000 --repeats 5 --output part_c/results/final_run2.csv
```

Wait for the performance program to finish, then stop terminal A with Ctrl+C. Retain the matching CSVs and metadata JSON. Use unique filenames for every run.

## Findings for report integration

- In this run, mean normalized server CPU at workload 20,000 was approximately 1.48% for CREATE, 3.02% for UPDATE and 3.23% for DELETE. These are percentages of total machine capacity, not single-core utilization.
- Mean sampled server RSS at workload 20,000 was approximately 504.5 MiB for CREATE, 851.1 MiB for UPDATE and 985.7 MiB for DELETE.
- Different operations ran at different times on the same JVM. Consequently, differences between operations can reflect earlier allocations and JVM history as well as the current operation. The run does not isolate a causal effect of workload on memory.
- Workload 100 has short phases and noisier CPU estimates. Hollow chart markers identify groups containing limited phases. Error bars show variation across the five repeats.
- RSS is not Java heap usage, and retained RSS alone does not prove a memory leak. A follow-up could repeat the suite with independent server restarts or vary experiment order, and use JVM/GC measurements to investigate retained allocations.

Refer to `results/final_run1_analysis/monitoring_results.md` for exact definitions. Use the original metadata JSON to document the actual Windows machine; do not copy another team member's hardware specifications unless they match.

## AI assistance disclosure

ChatGPT assisted with the resource collection/analysis scripts, command guidance and result interpretation. The experiments were executed on the contributor's Windows machine. Retain the relevant conversation/prompts as required by the course's AI disclosure instructions.
