"""Run resumable cold SHA solve comparisons against the frozen corpus."""
import argparse
import csv
from hashlib import sha256 as hash_bytes
from itertools import product
import json
from pathlib import Path
import shlex

from frobenius import MANIFEST, ROOT, cases, need, record, sha_case, sha256
from validate.model import read_model

FREEZE = json.loads((ROOT / "benchmarks/gemini-followup/freeze.json").read_text())["combined"]
ORDERS = ("ascending", "bit-reversed")
CPU = 5


def order_flags(flags, optimize, fusion, kernel):
    removed = ("--copt=", "--packed-aig-fuse=", "--packed-codegen=", "--packed-codegen-forward")
    base = [flag for flag in flags if not flag.startswith(removed)]
    base += ["--copt=" + optimize, "--packed-aig-fuse=" + fusion]
    if kernel == "jit":
        return [*base, "--packed-codegen=avx512", "--packed-codegen-forward"]
    return [*base, "--packed-codegen=off", "--packed-kernel=avx2-grouped"]


def inspect_fields(log, label):
    prefix = "c " + label + " "
    for line in log.splitlines():
        if line.startswith(prefix):
            return dict(value.split("=", 1) for value in line[len(prefix):].split())
    return {}


def trial(folder, case, track, width, binary, flags, variant, repetition, sequence, search_order, binary_hash, timeout):
    config = dict(input_sha256=case["unpacked_sha256"], binary_sha256=binary_hash, cpu=CPU, flags=flags,
                  width=width, variant=variant, trial=repetition, sequence=sequence, order=search_order, timeout_s=timeout)
    target = folder / f"{track}-{case['id']}" / variant / str(repetition)
    summary = target / "trial.json"
    if summary.is_file():
        saved = json.loads(summary.read_text())
        need(saved["config"] == config, f"Cannot resume changed configuration at {target}")
        return saved["row"]
    result = sha_case(case, binary, flags, target, timeout, CPU, False)
    packed = result.get("diagnostics", {}).get("packed_stats", {})
    phase = result.get("diagnostics", {}).get("circuit_seconds", {})
    copt = result.get("diagnostics", {}).get("copt_decision", {})
    diagnostics = (target / "solver.stderr").read_text(errors="replace") if (target / "solver.stderr").exists() else ""
    mapping = inspect_fields(diagnostics, "packed_input_order")
    rank = ""
    if "search_order" in packed:
        need(packed["search_order"] == search_order, f"wrong executed counter order at {target}")
    if packed.get("stop") == "hit" and "witness_counter" in packed and result["event"] == "SOLVED":
        variables = [int(pin) for pin in mapping["variables"].split(",") if pin]
        model = read_model((target / "solver.stdout").read_text().splitlines(), 2**31 - 1)
        measured = sum(int(model[pin]) << bit for bit, pin in enumerate(variables))
        need(measured == int(packed["witness_counter"]), f"model and counter rank disagree at {target}")
        if "accepted" in case:
            rank = min(sum((value >> (pin - 1) & 1) << bit for bit, pin in enumerate(variables))
                       for value in case["accepted"])
            need(measured == rank, f"multi-witness circuit returned a later witness at {target}")
    if case["id"] == f"k{width:02d}":
        bits = f"{0x9e3779b9 % (1 << width):0{width}b}"
        rank = int(bits[::-1] if search_order == "bit-reversed" else bits, 2)
        if width >= 9 and packed.get("stop") == "hit" and result["event"] == "SOLVED":
            batch = 64 * int(packed["words_per_batch"])
            expected = min(1 << width, batch * (rank // batch + 1))
            need(int(packed["assignments"]) == expected, f"Wrong witness rank at {target}")
    row = dict(track=track, case=case["id"], digest_verification=result.get("digest", ""), event=result["event"],
               solver_s=result.get("wall_seconds"), checker_s=result.get("checker_seconds"),
               total_s=result.get("total_seconds"), rss_kib=result.get("process", {}).get("peak_rss_kib"),
               copt=copt.get("mode", ""), read_s=phase.get("read", ""), optimize_s=phase.get("optimize", ""),
               encode_s=phase.get("encode", ""), cut_s=packed.get("aig_cut_seconds", ""),
               plan_s=packed.get("plan_seconds", ""), codegen_s=packed.get("codegen_seconds", ""),
               eval_s=packed.get("eval_seconds", ""), code_bytes=packed.get("code_bytes", ""),
               fused_maj3=packed.get("fused_maj3", ""), fused_xor3=packed.get("fused_xor3", ""),
               requested_kernel=packed.get("requested_kernel", ""), executed_kernel=packed.get("executed_kernel", ""),
               gate_schedule=packed.get("gate_schedule", ""), packed_stop=packed.get("stop", ""),
               isa_fallback=packed.get("isa_fallback", ""), assignments=packed.get("assignments", ""),
               batch_words=packed.get("words_per_batch", ""), witness_rank=rank, measured_rank=packed.get("witness_counter", ""),
               counter_to_input=mapping.get("variables", ""),
               **{**config, "flags": shlex.join(flags)})
    record(summary, dict(config=config, row=row))
    print(track, case["id"], variant, repetition, row["event"], row["solver_s"], row["executed_kernel"],
          row["assignments"], flush=True)
    return row


def run(args):
    manifest = json.loads(MANIFEST.read_text())
    binary_hash = sha256(args.binary)
    if args.phase in ("control", "reference"):
        need(binary_hash == FREEZE["binary_sha256"], "The frozen combined executable has changed")
    groups = []
    if args.phase == "fresh-order":
        selected = json.loads(args.inputs.read_text())
        for row in selected:
            track, width = row["track"], row["k"]
            flags = FREEZE[f"public_{track}_flags"]
            if "accepted" in row:
                flags = [flag for flag in flags if flag != "--packed-frontier" and not flag.startswith("--packed-wall-ms=")]
                flags += ["--packed-budget-ms=5000"]
            variants = [(kind, kind, [*flags, "--packed-search-order=" + kind]) for kind in ORDERS]
            groups.append((track, width, row, variants))
    else:
        for track in ("aig", "cnf") if args.phase in ("control", "crossover") else ("cnf", "aig"):
            if args.phase == "crossover" and track == "cnf":
                continue
            widths = args.widths
            if widths is None:
                if args.phase in ("control", "crossover"):
                    widths = list(range(17, 22)) if track == "aig" else [18, 20]
                elif args.phase == "reference":
                    widths = [32]
                else:
                    widths = list(range(1, 33))
            selected = cases(manifest, argparse.Namespace(track=track, cases=[str(n) for n in widths], cases_file=None))
            if args.phase in ("control", "crossover") and track == "aig":
                held = json.loads((ROOT / "benchmarks/post-release/holdout.json").read_text())
                selected.extend(case for case in held if case["id"] == "adder-mux-19-holdout-aig")
            if args.phase == "crossover":
                selected.extend(json.loads(args.inputs.read_text()))
            for row in selected:
                flags = FREEZE[f"public_{track}_flags"]
                width = int(row["id"][1:]) if row["id"].startswith("k") else row.get("k", row.get("primary_inputs"))
                variants = [("auto", "ascending", flags)]
                if args.phase == "control" and track == "aig":
                    variants.extend((f"{opt}-{fusion}-{engine}", "ascending", order_flags(flags, opt, fusion, engine))
                                    for opt, fusion, engine in product(("off", "rewrite"), ("off", "both"),
                                                                        ("interpreter", "jit")))
                if args.phase == "ladders":
                    if args.production_default:
                        variants = [("default", "ascending", flags)]
                    else:
                        variants = [(kind, kind, [*flags, "--packed-search-order=" + kind]) for kind in ORDERS]
                if args.phase == "crossover":
                    experiment = [flag for flag in flags if not flag.startswith("--packed-aig-fuse=")]
                    experiment += ["--packed-aig-crossover=early-jit"]
                    variants = [(base + "-" + order, order, [*selected_flags, "--packed-search-order=" + order])
                                for base, selected_flags in (("combined", flags), ("early-jit", experiment))
                                for order in ORDERS]
                groups.append((track, width, row, variants))
    args.output.mkdir(parents=True, exist_ok=True)
    files = []
    sequence = 0
    for index, (track, width, input_case, variants) in enumerate(groups):
        case = {**input_case, "path": str(ROOT / input_case["path"])}
        need(sha256(Path(case["path"])) == case["unpacked_sha256"], "Benchmark input changed")
        for repetition in range(args.repetitions):
            rotate = (index + repetition) % len(variants)
            for variant, order, flags in variants[rotate:] + variants[:rotate]:
                row = trial(args.output, case, track, width, args.binary, flags, variant, repetition,
                            sequence, order, binary_hash, 300)
                files.append(row)
                sequence += 1
                path = args.output / "trials.csv"
                with path.with_suffix(".tmp").open("w") as stream:
                    writer = csv.DictWriter(stream, row, lineterminator="\n")
                    writer.writeheader()
                    writer.writerows(files)
                path.with_suffix(".tmp").replace(path)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("phase", choices=("control", "reference", "ladders", "fresh-order", "crossover"))
    cli.add_argument("binary", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--repetitions", type=int, default=1)
    cli.add_argument("--widths", type=int, nargs="+")
    cli.add_argument("--production-default", action="store_true", help="check the default without an order override")
    cli.add_argument("--inputs", type=Path, help="locked fresh manifest for the requested study")
    args = cli.parse_args()
    if args.phase in ("fresh-order", "crossover") and args.inputs is None:
        cli.error("--inputs is required for the selected phase")
    if args.production_default and args.phase != "ladders":
        cli.error("--production-default requires the ladders phase")
    if args.repetitions < 1:
        cli.error("--repetitions must be positive")
    run(args)
