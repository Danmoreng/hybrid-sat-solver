"""Compare packed kernels on fixed AIG or actual recovered-CNF assignment intervals."""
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


def measure(binary, case, args, begin, count, kernel, folded, fusion, codegen, trial_dir):
    trial_dir.mkdir(parents=True, exist_ok=True)
    saved = trial_dir / "trial.json"
    if args.track == "cnf":
        front = ["--cnf-circuit=large", f"--cnf-recovery-index={args.cnf_index}", f"--packed-fuse={fusion}"]
    else:
        front = [arg if arg != "--copt=rewrite" else f"--copt={args.aig_copt}" for arg in AIG]
        if fusion != "off":
            front.append(f"--packed-aig-fuse={fusion}")
    flags = ["--packed-fold-parity"] if folded else []
    if codegen != "off":
        flags.append(f"--packed-codegen={codegen}")
    profile = "--frobenius=ryzen" if args.track == "cnf" else "--frobenius=adaptive"
    if saved.exists():
        process = json.loads(saved.read_text())["process"]
    else:
        process = execute([binary, *front, profile, f"--packed-max-free={args.max_free}",
                           f"--packed-kernel={kernel}", f"--packed-interval={begin}:{count}", *flags, case["path"]],
                          trial_dir, "solver", args.timeout, MEMORY, args.cpu)
    stdout, stderr = (read_log(trial_dir, process[key]) for key in ("stdout", "stderr"))
    failure = failure_kind(process, stdout, stderr)
    need(failure is None and process["exit_code"] == 0, f"{trial_dir}: {failure or stderr}")
    interval = fields(stdout, "packed_interval")
    packed = fields(stderr, "packed_stats")
    need(int(interval["begin"]) == begin and int(interval["count"]) == count, "wrong evaluated interval")
    need(packed["executed_kernel"] == kernel, f"requested {kernel}, executed {packed['executed_kernel']}")
    need(not folded or packed["folded_parity"] == "1", f"parity folding unavailable for {kernel}")
    code_bytes = int(packed.get("code_bytes", 0))
    need(codegen == "off" or code_bytes > 0, f"no generated code executed in {trial_dir}")
    evaluation = float(packed["eval_seconds"])
    need(evaluation > 0, f"missing kernel timing in {trial_dir}")
    order = ""
    if args.track == "cnf":
        order = fields(stderr, "packed_input_order")["variables"]
        variables = [int(var) for var in order.split(",") if var]
        original = case.get("primary_variables", range(1, input_width(case) + 1))
        need(len(variables) == len(original) and set(variables) == set(original),
             f"wrong original variables in {trial_dir}")
        if args.public_witness:
            need(variables == list(original), "public witness is bound to the original input order")
    hits = int(interval["hits"])
    need(not args.require_hits or hits > 0, f"no hit in {trial_dir}")
    known = case.get("fingerprint")
    if known and (known["begin"], known["count"]) == (begin, count):
        need((hits, interval["checksum"], order) == (known["hits"], known["checksum"], known["input_order"]),
             f"independent fingerprint differs in {trial_dir}")
    if not saved.exists():
        record(saved, dict(process=process, packed=packed, interval=interval, input_order=order))
    return dict(begin=begin, assignments=count, hits=hits, checksum=interval["checksum"], input_order=order,
                plan_s=float(packed["plan_seconds"]), eval_s=evaluation,
                assignments_s=count / evaluation, ns_assignment=1e9 * evaluation / count,
                packed_s=float(packed["seconds"]), wall_s=process["wall_seconds"], cpu_s=process["cpu_seconds"],
                rss_kib=process["peak_rss_kib"], scratch_slots=int(packed["scratch_slots"]),
                node_visits=int(packed["node_visits"]), plan_gates=int(packed.get("plan_gates", 0)),
                fused_maj3=int(packed.get("fused_maj3", 0)), fused_xor3=int(packed.get("fused_xor3", 0)),
                code_bytes=code_bytes, codegen_s=float(packed.get("codegen_seconds", 0)),
                scratch_mod64=packed.get("scratch_mod64", ""),
                aig_removed_gates=packed.get("aig_removed_gates", ""), aig_cut_s=packed.get("aig_cut_seconds", ""))


def input_width(case):
    return len(case["bits"]) if "bits" in case else case["primary_inputs"]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    cli.add_argument("--binary", type=Path, required=True)
    cli.add_argument("--public", nargs="+", default=[])
    cli.add_argument("--track", choices=("aig", "cnf"), default="aig")
    cli.add_argument("--cnf-index", default="compact")
    cli.add_argument("--aig-copt", choices=("off", "rewrite", "auto"), default="rewrite")
    cli.add_argument("--cases-file", type=Path, default=ROOT / "benchmarks/frobenius/ryzen-fresh-development.json")
    starts = cli.add_mutually_exclusive_group()
    starts.add_argument("--public-witness", action="store_true", help="center intervals near the known public nonce")
    starts.add_argument("--start", action="append", type=lambda number: int(number, 0),
                        help="evaluate an exact start offset (decimal or 0x hex, repeatable)")
    cli.add_argument("--require-hits", action="store_true")
    cli.add_argument("--fusion", action="append", choices=("off", "maj3", "xor3", "both"))
    cli.add_argument("--aig-fusion", action="append", choices=("off", "maj3", "xor3", "both"))
    cli.add_argument("--codegen", action="append", choices=("off", "avx2", "avx512"),
                     help="circuit-specific generation on matching kernels")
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
    need(not args.start or len(args.start) == len(set(args.start)), "interval starts must be distinct")
    need(len(set(args.kernel)) == len(args.kernel), "kernel list has duplicates")
    need(not args.fusion or args.track == "cnf", "fusion is available for CNF recovery")
    need(not args.aig_fusion or args.track == "aig", "AIG fusion requires direct AIG input")
    need(not args.public_witness or not args.fresh, "the known nonce applies only to the public ladder")
    modes = args.fusion or args.aig_fusion or ["off"]
    need(len(set(modes)) == len(modes), "fusion list has duplicates")
    folds = (False, True) if args.compare_fold_parity else (False,)
    codegen = args.codegen or ["off"]
    need(len(set(codegen)) == len(codegen), "code generation mode list has duplicates")
    need(not args.compare_fold_parity or codegen == ["off"], "folding and code generation are separate studies")
    engines = {"avx2": "avx2", "avx2-grouped": "avx2", "avx512-ternary-grouped": "avx512"}
    need(all(option == "off" or option in {engines.get(kernel) for kernel in args.kernel} for option in codegen),
         "code generation requires a matching kernel")
    choices = [(kernel, fold, fusion, compiler) for kernel in args.kernel for fusion in modes for fold in folds
               for compiler in codegen if compiler == "off" or compiler == engines.get(kernel)]
    manifest = json.loads(MANIFEST.read_text())
    selected = cases(manifest, argparse.Namespace(track=args.track, cases=args.public, cases_file=None)) if args.public else []
    if args.fresh:
        selected += cases(manifest, argparse.Namespace(track=args.track, cases=args.fresh, cases_file=args.cases_file))
    need(selected and len(selected) == len(args.public) + len(args.fresh), "unknown or duplicate input")
    for case in selected:
        source = Path(case["path"]).resolve()
        need(source.suffix == "." + args.track and sha256(source) == case["unpacked_sha256"], f"invalid input {source}")
        case["path"] = str(source)
        domain = 1 << input_width(case)
        count = min(domain, args.assignments)
        if args.start:
            need(all(0 <= begin <= domain - count for begin in args.start), f"interval outside {case['id']}")
            begins = args.start
        elif args.public_witness:
            nonce = 0x9E3779B9 & (domain - 1)
            begins = [min(domain - count, max(0, nonce - count // 2 + 7))]
        else:
            begins = [(domain - count) // 3]
        case["interval_count"] = count
        case["interval_starts"] = begins
    binary = args.binary.resolve()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    config = dict(binary=str(binary), binary_sha256=sha256(binary), cases=selected, variants=choices,
                  cpu=args.cpu, max_free=args.max_free, repeats=args.repetitions, timeout=args.timeout,
                  track=args.track, cnf_index=args.cnf_index, aig_copt=args.aig_copt,
                  public_witness=args.public_witness, require_hits=args.require_hits,
                  runner_sha256=sha256(Path(__file__)))
    run = output / "run.json"
    if run.exists():
        previous = json.loads(run.read_text())
        need(all(previous.get(key) == value for key, value in json.loads(json.dumps(config)).items()
                 if key != "runner_sha256"), "saved interval settings differ")
    else:
        record(run, config)
    with (output / "trials.csv").open("w") as result:
        writer = None
        windows = ((case, begin) for case in selected for begin in case["interval_starts"])
        for index, (case, begin) in enumerate(windows):
            count = case["interval_count"]
            case_dir = output / case["id"]
            if len(case["interval_starts"]) > 1:
                case_dir /= str(begin)
            expected = None
            for trial in range(args.repetitions):
                rotation = (index + trial) % len(choices)
                for kernel, folded, fusion, codegen in choices[rotation:] + choices[:rotation]:
                    variant = kernel + ("+folded" if folded else "")
                    if args.track == "cnf" or fusion != "off":
                        variant += "+" + fusion
                    if codegen != "off":
                        variant += "+codegen-" + codegen
                    directory = case_dir / variant / str(trial)
                    metrics = measure(binary, case, args, begin, count, kernel, folded, fusion, codegen, directory)
                    fingerprint = (metrics["hits"], metrics["checksum"], metrics["input_order"])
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
                    print(f"{case['id']} at {begin} {variant} {trial} {metrics['assignments_s']:.0f} assignments/s", flush=True)


if __name__ == "__main__":
    main()
