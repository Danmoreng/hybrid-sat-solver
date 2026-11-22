"""Compare exact small Boolean projection by enumeration, packed masks and Walsh coefficients."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import random
from statistics import median
import sys
import time

from process import execute

CASES = {
    "affine-8": (8, 3), "affine-12": (12, 4), "mixed-12": (12, 4),
    "mixed-14": (14, 4), "uniform-14": (14, 4),
}
PROFILES = ("enumerated", "packed", "walsh")
LIMIT = 2


def table(name):
    variables, interface = CASES[name]
    size = 1 << variables
    if name.startswith("uniform"):
        return random.Random(674819).getrandbits(size), variables, interface
    result = 0
    for assignment in range(size):
        value = (assignment & 0x36AD).bit_count() % 2
        if name.startswith("mixed"):
            value = (value and (assignment & 0x2C93).bit_count() % 2) or bool(assignment & 0x80)
        result |= int(value) << assignment
    return result, variables, interface


def enumerated(bits, variables, interface):
    groups = [0] * (1 << interface)
    mask = len(groups) - 1
    for assignment in range(1 << variables):
        groups[assignment & mask] += (bits >> assignment) & 1
    return groups


def packed(bits, variables, interface):
    lanes = 1 << variables
    full = (1 << lanes) - 1
    masks = []
    for index in range(interface):
        width = 1 << index
        ones = (1 << width) - 1
        masks.append(full // ((1 << (2 * width)) - 1) * (ones << width))
    groups = []
    for value in range(1 << interface):
        selected = bits
        for index, mask in enumerate(masks):
            selected &= mask if value & (1 << index) else full ^ mask
        groups.append(selected.bit_count())
    return groups


def transform(values):
    width = 1
    while width < len(values):
        for start in range(0, len(values), 2 * width):
            for left in range(start, start + width):
                right = left + width
                a, b = values[left], values[right]
                values[left], values[right] = a + b, a - b
        width *= 2


def walsh(bits, variables, interface):
    coefficients = [(bits >> assignment) & 1 for assignment in range(1 << variables)]
    transform(coefficients)
    restricted = coefficients[:1 << interface]
    transform(restricted)
    return [count // len(restricted) for count in restricted]


OPERATIONS = dict(enumerated=enumerated, packed=packed, walsh=walsh)


def worker(profile, name):
    args = table(name)
    runs = []
    result = None
    for _ in range(12):
        began = time.perf_counter_ns()
        result = OPERATIONS[profile](*args)
        runs.append(time.perf_counter_ns() - began)
    return {"counts": result, "kernel_ns": median(runs)}


def run(args):
    budget = len(CASES) * len(PROFILES) * args.repetitions * LIMIT
    if args.cpu not in os.sched_getaffinity(0) or not 1 <= args.repetitions <= 5 or not budget <= args.core_seconds <= 900:
        raise ValueError("invalid core-second budget, CPU or repetition count")
    args.output.mkdir(parents=True)
    expected, digests = {}, {}
    for case in CASES:
        bits, variables, interface = table(case)
        data = bits.to_bytes((1 << variables) // 8, "little")
        digests[case] = sha256(data).hexdigest()
        lanes = [(byte >> i) & 1 for byte in data for i in range(8)]
        expected[case] = [sum(lanes[i::1 << interface]) for i in range(1 << interface)]
    script = Path(__file__).resolve()
    (args.output / "run.json").write_text(json.dumps({
        "argv": sys.argv, "cpu": args.cpu, "python": sys.version, "inputs": digests,
        "source_sha256": sha256(script.read_bytes()).hexdigest(), "checked_counts": expected,
        "limits": {"wall_seconds": LIMIT, "core_seconds": budget, "memory_bytes": 256 * 1024**2},
    }, indent=2) + "\n")
    schedule = [(case, profile, repeat) for case in CASES for profile in PROFILES for repeat in range(args.repetitions)]
    random.Random(674831).shuffle(schedule)
    rows = []
    with (args.output / "runs.jsonl").open("x", buffering=1) as log:
        for i, (case, profile, repeat) in enumerate(schedule):
            proc = execute([sys.executable, script, "--worker", profile, case], args.output, f"{i:04}",
                           LIMIT, 256 * 1024**2, args.cpu)
            metrics = {}
            if proc["timed_out"]:
                status = "TIMEOUT"
            elif proc["exit_code"]:
                status = "ERROR"
            else:
                metrics = json.loads((args.output / proc["stdout"]).read_text())
                status = "VERIFIED" if metrics["counts"] == expected[case] else "MISMATCH"
            row = dict(case=case, profile=profile, repeat=repeat, status=status, process=proc, **metrics)
            rows.append(row)
            log.write(json.dumps(row) + "\n")
    lines = ["| Case | Enumerated (µs) | Packed (µs) | Walsh (µs) |", "| --- | ---: | ---: | ---: |"]
    for case in CASES:
        cells = [case]
        for profile in PROFILES:
            ns = [r["kernel_ns"] for r in rows if (r["case"], r["profile"], r["status"]) == (case, profile, "VERIFIED")]
            cells.append(f"{median(ns) / 1000:.2f}" if ns else "—")
        lines.append("| " + " | ".join(cells) + " |")
    (args.output / "report.md").write_text("\n".join(lines) + "\n")
    return int(any(row["status"] != "VERIFIED" for row in rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", nargs=2)
    parser.add_argument("--cpu", type=int, default=min(os.sched_getaffinity(0)))
    parser.add_argument("--repetitions", type=int, default=4)
    parser.add_argument("--core-seconds", type=int, default=120)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.worker:
        print(json.dumps(worker(*args.worker)))
    else:
        if args.output is None:
            parser.error("--output is required")
        raise SystemExit(run(args))
