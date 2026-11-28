"""Rotate AVX-512 JIT candidates over identical, independently anchored SHA intervals."""
import argparse
import csv
import json
from pathlib import Path
import shlex

from frobenius import AIG, MANIFEST, MEMORY, ROOT, cases, need, read_log, record, sha256
from frobenius_intervals import fields
from process import execute

PUBLIC_WITNESS = 0x9E3779B9
STAT_KEYS = ("code_bytes", "codegen_seconds", "plan_seconds", "eval_seconds", "plan_gates", "scratch_slots",
             "forward_loads", "forward_stores", "jit_loads", "jit_stores", "jit_copies", "jit_folded",
             "jit_final_stores", "jit_spills", "jit_disp8", "jit_disp32", "jit_bases", "jit_peak_residents")


def benchmark(args):
    names = {}
    for spec in args.variant:
        name, binary, *flags = shlex.split(spec)
        need(name not in names and name.replace("-", "").isalnum(), f"invalid or duplicate variant {name}")
        path = Path(binary).resolve()
        names[name] = (path, sha256(path), flags)
    manifest = json.loads(MANIFEST.read_text())
    case, = cases(manifest, argparse.Namespace(track=args.track, cases=[str(args.width)], cases_file=None))
    source = ROOT / case["path"]
    input_hash = sha256(source)
    need(input_hash == case["unpacked_sha256"], f"input changed at {source}")
    if args.track == "aig":
        common = [*("--copt=auto" if flag == "--copt=rewrite" else flag for flag in AIG), "--packed-aig-fuse=both"]
    else:
        common = ["--cnf-circuit=large", "--cnf-recovery-index=compact", "--packed-fuse=both"]
    common += ["--frobenius=ryzen", "--packed-max-free=32", "--packed-kernel=avx512-ternary-grouped",
               "--packed-codegen=avx512", "--packed-order=locality", "--packed-codegen-forward"]
    domain = 1 << args.width
    witness = PUBLIC_WITNESS % domain
    start = max(0, min(witness - args.count // 2 + 7, domain - args.count)) if args.start is None else args.start
    need(args.cpu >= 0 and args.repetitions > 0 and 0 <= start < start + args.count <= domain, "invalid study bounds")
    need((start <= witness < start + args.count) == bool(args.hits), "public witness differs from selected window")
    target = args.output.resolve()
    target.mkdir(parents=True, exist_ok=True)
    freeze = dict(variants={name: dict(sha256=entry[1], flags=entry[2]) for name, entry in names.items()},
                  common=common, track=args.track, case=case["id"], input_sha256=input_hash, cpu=args.cpu,
                  repetitions=args.repetitions, begin=start, count=args.count, hits=args.hits)
    config = target / "run.json"
    if config.exists():
        need(json.loads(config.read_text()) == freeze, f"configuration changed at {target}")
    else:
        record(config, freeze)
    checksum = None
    options = list(names)
    with (target / "trials.csv").open("w") as stream:
        writer = None
        for repeat in range(args.repetitions):
            first = repeat % len(options)
            for name in options[first:] + options[:first]:
                binary, binary_hash, flags = names[name]
                folder = target / name / str(repeat)
                folder.mkdir(parents=True, exist_ok=True)
                saved = folder / "trial.json"
                if saved.exists():
                    row = json.loads(saved.read_text())["row"]
                else:
                    process = execute([binary, *common, *flags, f"--packed-interval={start}:{args.count}", source],
                                      folder, "solver", 85, MEMORY, args.cpu)
                    need(process["exit_code"] == 0, f"interval failed at {folder}")
                    diagnostics = read_log(folder, process["stderr"])
                    packed = fields(diagnostics, "packed_stats")
                    if args.track == "cnf":
                        input_order = fields(diagnostics, "packed_input_order")["variables"]
                        need([int(var) for var in input_order.split(",")] == list(range(1, args.width + 1)),
                             f"original input order changed at {folder}")
                    interval = fields(read_log(folder, process["stdout"]), "packed_interval")
                    need(packed["executed_kernel"] == "avx512-ternary-grouped" and int(packed["code_bytes"]),
                         f"generated code was not used at {folder}")
                    need((int(interval["begin"]), int(interval["count"]), int(interval["hits"])) ==
                         (start, args.count, args.hits), f"incorrect assignment work at {folder}")
                    row = dict(track=args.track, case=case["id"], variant=name, trial=repeat, binary_sha256=binary_hash,
                               input_sha256=input_hash, cpu=args.cpu, flags=shlex.join([*common, *flags]),
                               begin=start, count=args.count, hits=args.hits, checksum=interval["checksum"],
                               assignments_s=args.count / float(packed["eval_seconds"]),
                               solver_s=process["wall_seconds"], rss_kib=process["peak_rss_kib"],
                               **{key: packed.get(key, "") for key in STAT_KEYS})
                    record(saved, dict(row=row, process=process))
                checksum = row["checksum"] if checksum is None else checksum
                need(row["checksum"] == checksum, f"fingerprint differs at {folder}")
                if writer is None:
                    writer = csv.DictWriter(stream, row, lineterminator="\n")
                    writer.writeheader()
                writer.writerow(row)
                stream.flush()
                print(args.track, name, repeat, round(row["assignments_s"]), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    cli.add_argument("--track", choices=("cnf", "aig"), required=True)
    cli.add_argument("--variant", action="append", required=True, metavar="'NAME BINARY [FLAGS]'")
    cli.add_argument("--width", type=int, default=32)
    cli.add_argument("--start", type=int)
    cli.add_argument("--count", type=int, default=2**23)
    cli.add_argument("--hits", type=int, choices=(0, 1), default=1)
    cli.add_argument("--cpu", type=int, default=5)
    cli.add_argument("--repetitions", type=int, default=5)
    benchmark(cli.parse_args())
