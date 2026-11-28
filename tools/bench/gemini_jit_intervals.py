"""Rotate packed-evaluator variants over independently checked SHA counter windows."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import shlex

from frobenius import AIG, MANIFEST, MEMORY, ROOT, cases, need, read_log, record, sha256
from frobenius_intervals import fields
from process import execute

PUBLIC_WITNESS = 0x9E3779B9
ORDERS = ("ascending", "bit-reversed")
STAT_KEYS = ("code_bytes", "codegen_seconds", "plan_seconds", "eval_seconds", "plan_gates", "scratch_slots",
             "requested_kernel", "executed_kernel", "gate_schedule", "isa_fallback", "aig_cut_seconds",
             "forward_loads", "forward_stores", "jit_loads", "jit_stores", "jit_copies", "jit_folded",
             "jit_final_stores", "jit_spills", "jit_disp8", "jit_disp32", "jit_bases", "jit_peak_residents")


def order_rank(bits, order):
    value = PUBLIC_WITNESS % (1 << bits)
    return value if order == "ascending" else int(f"{value:0{bits}b}"[::-1], 2)


def window_fingerprint(begin, count, witness):
    # The independently known public witness supplies the only nonzero mask.
    prime, state, modulus = 0x100000001b3, 0xcbf29ce484222325, 1 << 64
    word, end = begin // 64, (begin + count + 63) // 64
    hits = int(begin <= witness < begin + count)
    if hits:
        witness_word, bit = divmod(witness, 64)
        state = state * pow(prime, witness_word - word, modulus) % modulus
        state = ((state ^ (1 << bit)) * prime) % modulus
        word = witness_word + 1
    return hits, state * pow(prime, end - word, modulus) % modulus


def selected_flag(flags, option, fallback):
    return next((flag.split("=", 1)[1] for flag in reversed(flags) if flag.startswith(option + "=")), fallback)


def flags_for(track, profile):
    if profile == "production":
        frozen = json.loads((ROOT / "benchmarks/gemini-followup/freeze.json").read_text())["combined"]
        flags = [flag for flag in frozen[f"public_{track}_flags"]
                 if flag != "--packed-frontier" and not flag.startswith("--packed-wall-ms=")]
        front = ["--aiger", "--expect", "0=1"] if track == "aig" else ["--cnf-circuit=large"]
        return [*front, *flags, "--packed-interval-policy=production"]
    if track == "aig":
        common = [*("--copt=auto" if flag == "--copt=rewrite" else flag for flag in AIG), "--packed-aig-fuse=both"]
    else:
        common = ["--cnf-circuit=large", "--cnf-recovery-index=compact", "--packed-fuse=both"]
    return [*common, "--frobenius=ryzen", "--packed-max-free=32", "--packed-kernel=avx512-ternary-grouped",
            "--packed-codegen=avx512", "--packed-order=locality", "--packed-codegen-forward"]


def counter_inputs(width, order):
    pins = range(1, width + 1) if order == "ascending" else range(width, 0, -1)
    return ",".join(map(str, pins))


def measure(args, target, binary, flags, common, source, start, count, order, expected):
    process = execute([binary, *common, *flags, f"--packed-interval={start}:{count}", source],
                      target, "solver", args.timeout, MEMORY, args.cpu)
    diagnostics = read_log(target, process["stderr"])
    output = read_log(target, process["stdout"])
    packed = fields(diagnostics, "packed_stats") if "c packed_stats " in diagnostics else {}
    row = dict(event="SOLVED", detail="", hits="", checksum="", assignments="", assignments_s="",
               solver_s=process["wall_seconds"], rss_kib=process["peak_rss_kib"], counter_to_input="",
               **{key: packed.get(key, "") for key in STAT_KEYS})
    if "c circuit_seconds " in diagnostics:
        phase = fields(diagnostics, "circuit_seconds")
        row.update(read_seconds=phase.get("read", ""), optimize_seconds=phase.get("optimize", ""))
    else:
        row.update(read_seconds="", optimize_seconds="")
    if "c copt_decision " in diagnostics:
        row["copt"] = fields(diagnostics, "copt_decision")["mode"]
    else:
        row["copt"] = selected_flag([*common, *flags], "--copt", "")
    if process["timed_out"]:
        row["event"] = "TIMEOUT"
        return row, process
    if process["exit_code"] != 0:
        if "packed interval failed" in diagnostics:
            row.update(event="UNAVAILABLE", detail=packed.get("stop", "packed_path_rejected"))
            return row, process
        raise ValueError(f"interval failed at {target}: {diagnostics[-320:]}")
    interval = fields(output, "packed_interval")
    if "c packed_input_order " in diagnostics:
        pins = fields(diagnostics, "packed_input_order")["variables"]
        need(pins == counter_inputs(args.width, order), f"original input order changed at {target}")
        row["counter_to_input"] = pins
    else:
        need(args.profile == "forced" and args.track == "aig" and order == "ascending",
             f"missing counter-to-input map at {target}")
    need(packed.get("search_order", "ascending") == order, f"wrong search order at {target}")
    need((int(interval["begin"]), int(interval["count"]), int(interval["hits"]), int(interval["checksum"])) ==
         (start, count, *expected), f"interval fingerprint differs from the independent oracle at {target}")
    need(int(packed["assignments"]) == count, f"incomplete work at {target}")
    evaluation = float(packed["eval_seconds"])
    need(evaluation > 0, f"missing evaluation time at {target}")
    row.update(hits=int(interval["hits"]), checksum=interval["checksum"], assignments=count,
               assignments_s=count / evaluation)
    if args.profile == "forced" and not int(packed["code_bytes"]) and flags_forced_codegen(common, flags):
        row.update(event="UNAVAILABLE", detail="generated evaluator fell back")
    return row, process


def flags_forced_codegen(common, flags):
    return selected_flag([*common, *flags], "--packed-codegen", "off") in ("avx2", "avx512")


def benchmark(args):
    names = {}
    for spec in args.variant:
        name, binary, *flags = shlex.split(spec)
        need(name not in names and name.replace("-", "").isalnum(), f"invalid or duplicate variant {name}")
        path = Path(binary).resolve()
        order = selected_flag(flags, "--packed-search-order", "ascending")
        need(order in ORDERS, f"invalid packed search order {order}")
        names[name] = (path, sha256(path), flags, order)
    manifest = json.loads(MANIFEST.read_text())
    case, = cases(manifest, argparse.Namespace(track=args.track, cases=[str(args.width)], cases_file=None))
    source = ROOT / case["path"]
    input_hash = sha256(source)
    need(input_hash == case["unpacked_sha256"], f"input changed at {source}")
    common = flags_for(args.track, args.profile)
    domain = 1 << args.width
    orders = {entry[3] for entry in names.values()}
    if args.start is None:
        need(len(orders) == 1, "a centered witness window needs one search order")
        witness = order_rank(args.width, next(iter(orders)))
        start = max(0, min(witness - args.count // 2 + 7, domain - args.count))
    else:
        start = args.start
    need(args.cpu >= 0 and args.repetitions > 0 and 0 <= start < start + args.count <= domain, "invalid study bounds")
    expected = {order: window_fingerprint(start, args.count, order_rank(args.width, order)) for order in orders}
    if args.hits is not None:
        need(all(hits == args.hits for hits, _ in expected.values()), "public witness differs from selected window")
    target = args.output.resolve()
    target.mkdir(parents=True, exist_ok=True)
    options = list(names)
    freeze = dict(variants={name: dict(sha256=entry[1], flags=entry[2], order=entry[3]) for name, entry in names.items()},
                  variant_order=options, common=common, track=args.track, case=case["id"], input_sha256=input_hash,
                  profile=args.profile, cpu=args.cpu, repetitions=args.repetitions, begin=start, count=args.count,
                  expected={order: list(result) for order, result in expected.items()}, timeout=args.timeout)
    identity = hashlib.sha256(json.dumps(freeze, sort_keys=True).encode()).hexdigest()
    config = target / "run.json"
    if config.exists():
        need(json.loads(config.read_text()) == freeze, f"configuration changed at {target}")
    else:
        record(config, freeze)
    with (target / "trials.csv").open("w") as stream:
        writer = None
        for repeat in range(args.repetitions):
            first = repeat % len(options)
            for run_index, name in enumerate(options[first:] + options[:first]):
                binary, binary_hash, flags, order = names[name]
                folder = target / name / str(repeat)
                folder.mkdir(parents=True, exist_ok=True)
                saved = folder / "trial.json"
                if saved.exists():
                    saved_trial = json.loads(saved.read_text())
                    need(saved_trial["row"]["configuration"] == identity, f"saved trial changed at {folder}")
                    row = saved_trial["row"]
                else:
                    measures, process = measure(args, folder, binary, flags, common, source, start, args.count, order,
                                                expected[order])
                    row = dict(configuration=identity, track=args.track, case=case["id"], variant=name, order=order,
                               profile=args.profile, trial=repeat, run_index=run_index, binary_sha256=binary_hash,
                               input_sha256=input_hash, cpu=args.cpu, flags=shlex.join([*common, *flags]),
                               begin=start, count=args.count, expected_hits=expected[order][0],
                               expected_checksum=expected[order][1], **measures)
                    record(saved, dict(row=row, process=process))
                if writer is None:
                    writer = csv.DictWriter(stream, row, lineterminator="\n")
                    writer.writeheader()
                writer.writerow(row)
                stream.flush()
                print(args.track, name, repeat, row["event"], row["assignments_s"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    cli.add_argument("--track", choices=("cnf", "aig"), required=True)
    cli.add_argument("--variant", action="append", required=True, metavar="'NAME BINARY [FLAGS]'")
    cli.add_argument("--profile", choices=("forced", "production"), default="forced")
    cli.add_argument("--width", type=int, default=32)
    cli.add_argument("--start", type=int)
    cli.add_argument("--count", type=int, default=2**23)
    cli.add_argument("--hits", type=int, choices=(0, 1))
    cli.add_argument("--cpu", type=int, default=5)
    cli.add_argument("--repetitions", type=int, default=5)
    cli.add_argument("--timeout", type=float, default=85)
    benchmark(cli.parse_args())
