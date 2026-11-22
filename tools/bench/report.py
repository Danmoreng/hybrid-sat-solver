"""Summarize a complete run without mixing timing regimes or dropping failures."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from statistics import median


def report(directory):
    run = json.loads((directory / "run.json").read_text())
    suite = json.loads((directory / "instances.json").read_text())
    rows = [json.loads(line) for line in (directory / "runs.jsonl").read_text().splitlines()]
    expected = {(profile, repeat, row["instance_id"])
                for profile in run["profiles"] for repeat in range(1, run["repetitions"] + 1)
                for row in suite["instances"]}
    observed = {(row["profile"], row["repetition"], row["instance"]) for row in rows}
    hashes = {row["instance_id"]: row["sha256"] for row in suite["instances"]}
    if (expected != observed or len(expected) != len(rows)
            or any(row["timing_regime"] != run["timing_regime"]
                   or row["input_sha256"] != hashes[row["instance"]] for row in rows)):
        raise ValueError("incomplete, duplicated, or mixed-regime results")

    limit = run["limits"]["solver_wall_seconds"]
    grouped = defaultdict(list)
    for row in rows:
        grouped[row["profile"]].append(row)

    def verified(row):
        return row["event"] == "SOLVED"

    def solver_time(row):
        return row["process"]["wall_seconds"]

    def nominal(values):
        return f"{median(values):.3f}" if values else "—"

    print(f"# {run['run_id']}")
    print(f"\n{len(suite['instances'])} instances, {run['repetitions']} repetitions, "
          f"one thread per solver, CPU {run['limits']['cpu']}. Regime `{run['timing_regime']}`. "
          f"Solver timeout {limit:g} s. Solver timing includes proof generation, excludes checker time.")
    if run["diagnostic_only"]:
        print("\nCapability diagnostic with verbose solver output.")
    print("\n| Profile | Verified SAT | Verified UNSAT | Median solver ms | PAR-2 s median [min, max] | "
          "Proof MiB (UNSAT total) | Median checker ms | Peak solver / checker MiB | Other events |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|---|")
    for profile in run["profiles"]:
        trials = grouped[profile]
        passed = [row for row in trials if verified(row)]
        counts = Counter(row["status"] for row in passed)
        unsat = [row for row in passed if row["status"] == "UNSAT"]
        proof_mib = sum(row["proof"]["bytes"] for row in unsat) / 1024**2
        checkers = [row["validation"]["process"] for row in trials if row["validation"]["process"]]
        peak_solver = max((row["process"]["peak_rss_kib"] or 0 for row in trials), default=0)
        peak_checker = max((proc["peak_rss_kib"] or 0 for proc in checkers), default=0)
        scores = [sum(solver_time(row) if verified(row) else 2 * limit for row in trials
                      if row["repetition"] == repeat) for repeat in range(1, run["repetitions"] + 1)]
        events = Counter(row["event"] for row in trials if not verified(row))
        par = f"{median(scores):.4f} [{min(scores):.4f}, {max(scores):.4f}]"
        print(f"| {profile} | {counts['SAT']} | {counts['UNSAT']} | "
              f"{nominal([1000 * solver_time(row) for row in passed])} | {par} | {proof_mib:.4f} | "
              f"{nominal([1000 * proc['wall_seconds'] for proc in checkers])} | "
              f"{peak_solver/1024:.1f} / {peak_checker/1024:.1f} | "
              f"{', '.join(f'{key}={value}' for key, value in sorted(events.items())) or '—'} |")

    print("\n## Per-instance median solver wall time in milliseconds\n")
    print("| Instance | " + " | ".join(run["profiles"]) + " |")
    print("|---|" + "---:|" * len(run["profiles"]))
    for instance in suite["instances"]:
        name = instance["instance_id"]
        cells = []
        for profile in run["profiles"]:
            subset = [row for row in grouped[profile] if row["instance"] == name]
            times = [1000 * solver_time(row) for row in subset if verified(row)]
            cells.append(f"{nominal(times)} ({len(times)}/{len(subset)})")
        print("| " + " | ".join([name, *cells]) + " |")

    if run["suite"] in {"xor", "xor-native", "components", "components-native", "policy",
                        "proof-policy", "proof-policy-native", "pivot", "pivot-native",
                        "xor-split", "xor-split-native",
                        "policy-native", "analogue30", "analogue30-native"}:
        families = sorted({row["source_family"] for row in rows})
        print("\n## Per-family median PAR-2 in seconds and verified trial count\n")
        print("| Family | " + " | ".join(run["profiles"]) + " |")
        print("|---|" + "---:|" * len(run["profiles"]))
        for family in families:
            cells = []
            for profile in run["profiles"]:
                subset = [row for row in grouped[profile] if row["source_family"] == family]
                scores = [sum(solver_time(row) if verified(row) else 2 * limit for row in subset
                              if row["repetition"] == repeat) for repeat in range(1, run["repetitions"] + 1)]
                solved = sum(verified(row) for row in subset)
                cells.append(f"{median(scores):.4f} ({solved}/{len(subset)})" if subset else "—")
            print("| " + " | ".join([family, *cells]) + " |")

    timings = ("wall_seconds", "cpu_seconds")
    for label, processes in (("Solvers", [row["process"] for row in rows]),
                             ("Checkers", [row["validation"]["process"] for row in rows
                                           if row["validation"]["process"]])):
        wall, cpu = (sum(proc[key] or 0 for proc in processes) for key in timings)
        print(f"\n{label} measured total {wall:.3f} wall-seconds, {cpu:.3f} CPU-seconds.")

    for row in rows:
        if "gauss" in row:
            print(f"\n{row['profile']} Gaussian elimination calls: {row['gauss']['elimination_calls']}. "
                  f"Matrix dimensions: {row['gauss']['matrix_dimensions']}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        report(args.run_dir)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(2, f"{error}\n")
