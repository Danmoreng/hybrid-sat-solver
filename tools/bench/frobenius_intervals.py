"""Compare packed kernels on the same fixed AIG assignment intervals."""
import argparse
import csv
import json
from pathlib import Path

from frobenius import AIG, MANIFEST, MEMORY, ROOT, cases, need, record, sha256
from process import execute
from profiles import failure_kind, read_log


def fields(text, label):
    prefix = f"c {label} "
    lines = [line.removeprefix(prefix) for line in text.splitlines() if line.startswith(prefix)]
    need(len(lines) == 1, f"expected one {label} record")
    return dict(field.split("=", 1) for field in lines[0].split())


def measure(binary, case, cpu, timeout, begin, count, kernel, trial_dir, max_free, folded):
    trial_dir.mkdir(parents=True)
    flags = ["--packed-fold-parity"] if folded else []
    process = execute([binary, *AIG, "--frobenius=adaptive", f"--packed-max-free={max_free}",
                       f"--packed-kernel={kernel}", f"--packed-interval={begin}:{count}", *flags, case["path"]],
                      trial_dir, "solver", timeout, MEMORY, cpu)
    stdout, stderr = (read_log(trial_dir, process[key]) for key in ("stdout", "stderr"))
    failure = failure_kind(process, stdout, stderr)
    need(failure is None and process["exit_code"] == 0, f"{trial_dir}: {failure or stderr}")
    interval = fields(stdout, "packed_interval")
    packed = fields(stderr, "packed_stats")
    need(int(interval["begin"]) == begin and int(interval["count"]) == count, "wrong evaluated interval")
    need(packed["executed_kernel"] == kernel, f"requested {kernel}, executed {packed['executed_kernel']}")
    need(not folded or packed["folded_parity"] == "1", f"parity folding unavailable for {kernel}")
    evaluation = float(packed["eval_seconds"])
    need(evaluation > 0, f"missing kernel timing in {trial_dir}")
    record(trial_dir / "trial.json", dict(process=process, packed=packed, interval=interval))
    return dict(begin=begin, assignments=count, hits=int(interval["hits"]), checksum=interval["checksum"],
                plan_s=float(packed["plan_seconds"]), eval_s=evaluation,
                assignments_s=count / evaluation, ns_assignment=1e9 * evaluation / count,
                packed_s=float(packed["seconds"]), wall_s=process["wall_seconds"],
                rss_kib=process["peak_rss_kib"], scratch_slots=int(packed["scratch_slots"]))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    cli.add_argument("--binary", type=Path, required=True)
    cli.add_argument("--public", nargs="+", default=[])
    cli.add_argument("--fresh", nargs="+", default=[])
    cli.add_argument("--kernel", action="append", required=True)
    cli.add_argument("--cpu", type=int, required=True)
    cli.add_argument("--repetitions", type=int, default=11)
    cli.add_argument("--assignments", type=int, default=2**19)
    cli.add_argument("--max-free", type=int, default=24)
    cli.add_argument("--compare-fold-parity", action="store_true")
    cli.add_argument("--timeout", type=float, default=10)
    args = cli.parse_args()
    need(args.assignments > 0 and args.repetitions > 0 and args.timeout > 0, "positive work and timeout required")
    need(len(set(args.kernel)) == len(args.kernel), "kernel list has duplicates")
    choices = [(kernel, False) for kernel in args.kernel]
    if args.compare_fold_parity:
        choices += [(kernel, True) for kernel in args.kernel]
    manifest = json.loads(MANIFEST.read_text())
    selected = cases(manifest, argparse.Namespace(track="aig", cases=args.public, cases_file=None)) if args.public else []
    if args.fresh:
        fresh = ROOT / "benchmarks/frobenius/ryzen-fresh-development.json"
        selected += cases(manifest, argparse.Namespace(track="aig", cases=args.fresh, cases_file=fresh))
    need(selected and len(selected) == len(args.public) + len(args.fresh), "unknown or duplicate input")
    for case in selected:
        source = Path(case["path"]).resolve()
        need(source.suffix == ".aig" and sha256(source) == case["unpacked_sha256"], f"invalid input {source}")
        case["path"] = str(source)
    binary = args.binary.resolve()
    output = args.output.resolve()
    output.mkdir(parents=True)
    record(output / "run.json", dict(binary=str(binary), binary_sha256=sha256(binary),
                                     cases=selected, kernels=choices, cpu=args.cpu, max_free=args.max_free,
                                     repeats=args.repetitions, max_assignments=args.assignments, timeout=args.timeout))
    with (output / "trials.csv").open("w") as result:
        writer = None
        for index, case in enumerate(selected):
            domain = 1 << len(case["bits"])
            count = min(domain, args.assignments)
            begin = (domain - count) // 3
            expected = None
            for trial in range(args.repetitions):
                rotation = (index + trial) % len(choices)
                for kernel, folded in choices[rotation:] + choices[:rotation]:
                    variant = kernel + ("+folded" if folded else "")
                    directory = output / case["id"] / variant / str(trial)
                    metrics = measure(binary, case, args.cpu, args.timeout, begin, count, kernel, directory,
                                      args.max_free, folded)
                    fingerprint = (metrics["hits"], metrics["checksum"])
                    if expected is None:
                        expected = fingerprint
                    need(fingerprint == expected, f"kernel result differs for {directory}")
                    row = dict(case=case["id"], input_sha256=case["unpacked_sha256"],
                               kernel=variant, trial=trial, **metrics)
                    if writer is None:
                        writer = csv.DictWriter(result, fieldnames=row, lineterminator="\n")
                        writer.writeheader()
                    writer.writerow(row)
                    result.flush()
                    print(f"{case['id']} {variant} {trial} {metrics['assignments_s']:.0f} assignments/s", flush=True)


if __name__ == "__main__":
    main()
