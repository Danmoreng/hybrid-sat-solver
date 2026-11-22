"""Export recorded public benchmark rows and optionally draw timing figures."""
import argparse
import csv
from hashlib import sha256
from io import StringIO
import json
from collections import Counter
from pathlib import Path


def load(run_dir):
    summary = json.loads((run_dir / "run.json").read_text())
    trials = [json.loads(line) for line in (run_dir / "runs.jsonl").read_text().splitlines()]
    limit = summary["limits"]["solver_wall_seconds"]
    return summary, limit, trials


def export(trials, limit, target):
    keys = ("profile", "instance", "source_family", "input_sha256", "repetition", "cpu", "status", "event")
    columns = (*keys, "validation_detail", "solver_wall_seconds", "solver_cpu_seconds", "proof_bytes",
               "checker_wall_seconds", "solver_peak_rss_kib", "par2_seconds", "log_directory")
    with (target / "trials.csv").open("w", encoding="utf-8", newline="") as file:
        output = csv.DictWriter(file, columns, lineterminator="\n")
        output.writeheader()
        for trial in trials:
            solver = trial["process"]
            validation = trial["validation"]
            row = {key: trial[key] for key in keys}
            output.writerow({**row, "validation_detail": validation["detail"],
                             "solver_wall_seconds": solver["wall_seconds"],
                             "solver_cpu_seconds": solver["cpu_seconds"],
                             "proof_bytes": (trial["proof"] or {}).get("bytes"),
                             "checker_wall_seconds": (validation["process"] or {}).get("wall_seconds"),
                             "solver_peak_rss_kib": solver["peak_rss_kib"],
                             "par2_seconds": solver["wall_seconds"] if trial["event"] == "SOLVED" else 2 * limit,
                             "log_directory": trial["log_directory"]})


def provenance(summary, run_dir, target):
    environment = summary["environment"]
    workers = environment if isinstance(environment, list) else [environment]
    host_fields = ("kernel", "os_release", "cpu", "memory", "selected_cpu", "selected_core_id",
                   "smt_siblings", "frequency_governor", "frequency_min_khz", "frequency_max_khz")
    used = ("candidate", "cadical", "kissat", "cryptominisat", "drat-trim", "cake_xlrup",
            "model_checker", "xor_checker", "component_checker")
    tools = {name: {field: summary["artifacts"][name][field] for field in (
        "commit", "source_commit", "sha256", "compile_commands_sha256") if field in summary["artifacts"][name]}
             for name in used}
    schedule_file = run_dir / "schedule.json"
    schedule = json.loads(schedule_file.read_text()) if schedule_file.is_file() else {}
    fields = ("run_id", "started_utc", "suite", "profiles", "repetitions", "timing_regime", "limits",
              "solver_budget_core_seconds", "worst_case_solver_core_seconds",
              "separate_checker_upper_bound_seconds", "input_manifest_sha256")
    record = {
        **{field: summary[field] for field in fields},
        "source_commit": summary["source"]["commit"],
        "compiler": summary["dependency_build"]["compiler"],
        "dependency_lock_sha256": summary["dependency_build"]["lock_sha256"],
        "corpus_lock_sha256": schedule.get("lock_sha256"),
        "original_manifest_sha256": schedule.get("manifest_sha256"),
        "raw_run_metadata_sha256": sha256((run_dir / "run.json").read_bytes()).hexdigest(),
        "raw_trials_sha256": sha256((run_dir / "runs.jsonl").read_bytes()).hexdigest(),
        "hosts": [{field: worker[field] for field in host_fields} for worker in workers],
        "tools": tools,
    }
    (target / "provenance.json").write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def plots(profiles, limit, trials, target, suite):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    matplotlib.rcParams.update({"svg.hashsalt": f"sat-solver-{suite}", "svg.fonttype": "none"})
    labels = {"policy-adaptive": "Adaptive", "adaptive-structured-gated": "Structured adaptive",
              "candidate": "Hybrid SAT (default)",
              "cadical-full": "CaDiCaL", "kissat": "Kissat", "cms-parity": "CryptoMiniSat (parity)"}
    split = "confirmation" if suite == "public-confirmation" else "development"

    def save_svg(figure, name):
        svg = StringIO()
        figure.savefig(svg, format="svg", metadata={"Date": None})
        (target / name).write_text("\n".join(line.rstrip() for line in svg.getvalue().splitlines()) + "\n",
                                   encoding="utf-8")

    fig, axis = plt.subplots(figsize=(8.0, 4.7), layout="constrained")
    for profile in profiles:
        times = sorted(t["process"]["wall_seconds"] for t in trials
                       if t["profile"] == profile and t["event"] == "SOLVED")
        axis.step([0, *times, limit], [0, *range(1, len(times) + 1), len(times)],
                  where="post", label=labels.get(profile, profile))
    axis.set(xlim=(0, limit), xlabel="Wall-clock solver time (s)", ylabel="Verified trials",
             title=f"Public {split} corpus · solved-count curves")
    axis.set_ylim(bottom=0)
    axis.grid(alpha=0.25)
    axis.legend(loc="upper left")
    save_svg(fig, "solved-count.svg")

    candidate = "adaptive-structured-gated" if "adaptive-structured-gated" in profiles else "policy-adaptive"
    paired = {}
    for trial in trials:
        if trial["profile"] in (candidate, "kissat"):
            key = trial["instance"], trial["repetition"]
            paired.setdefault(key, {})[trial["profile"]] = trial
    paired = {key: pairs for key, pairs in paired.items() if {candidate, "kissat"} <= pairs.keys()}
    if not paired:
        return
    fig, axis = plt.subplots(figsize=(5.8, 5.2), layout="constrained")
    values = {key: Counter() for key in ("Both verified", "One unsolved", "Both unsolved")}
    for pair in paired.values():
        adaptive, kissat = pair[candidate], pair["kissat"]
        x_ok, y_ok = adaptive["event"] == "SOLVED", kissat["event"] == "SOLVED"
        category = "Both verified" if x_ok and y_ok else ("One unsolved" if x_ok or y_ok else "Both unsolved")
        x = adaptive["process"]["wall_seconds"] if x_ok else limit
        y = kissat["process"]["wall_seconds"] if y_ok else limit
        values[category][x, y] += 1
    minimum = min(val for points in values.values() for pair in points for val in pair) * 0.75
    for (category, points), marker in zip(values.items(), ("o", "^", "s"), strict=True):
        if points:
            axis.scatter(*zip(*points), s=[24 + 5 * count for count in points.values()],
                         marker=marker, label=category, alpha=0.85)
    axis.plot([minimum, limit], [minimum, limit], linewidth=1, color="grey", zorder=0)
    axis.set(xscale="log", yscale="log", xlim=(minimum, 1.12 * limit), ylim=(minimum, 1.12 * limit),
             xlabel=f"{labels[candidate]} solver wall time (s)", ylabel="Kissat solver wall time (s)",
             title="Paired runtime · unsolved trials shown at the cap")
    axis.set_aspect("equal")
    axis.grid(alpha=0.25)
    axis.legend(loc="lower right")
    save_svg(fig, "paired-runtimes.svg")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--run-dir", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--plots", action="store_true", help="requires Matplotlib")
    cli.add_argument("--metadata", action="store_true", help="export portable experiment and tool identities")
    args = cli.parse_args()
    summary, limit, trials = load(args.run_dir)
    args.output.mkdir(parents=True, exist_ok=True)
    export(trials, limit, args.output)
    if args.metadata:
        provenance(summary, args.run_dir, args.output)
    if args.plots:
        plots(summary["profiles"], limit, trials, args.output, summary["suite"])


if __name__ == "__main__":
    main()
