"""Compare cardinality and weighted PB pipelines with a Bitwuzla source reference."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import random
import re
import shutil
from statistics import median
import sys
import tempfile
import time
import urllib.request
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build_deps import DEPS, ROOT, capture, sha256
from circuit_run import SOLVER_LIMIT, CHECKER_LIMIT, MEMORY, stage
from process import execute
from profiles import read_log
from run import artifacts, environment, source_identity
from validate.model import read_status
sys.path.insert(0, str(ROOT / "tools/validate"))
from cardinality import read_cardinality, satisfies
from pb import read_pb, satisfies as weighted_satisfies

MODES = ("sequential", "totalizer", "network", "bdd", "binary", "bitwuzla")
WEIGHTED_MODES = ("off", "slack", "bitwuzla")
CARRY_MODES = ("slack", "carry", "bitwuzla")
CUT_MODES = ("slack", "cuts", "bitwuzla")


def bitwuzla():
    pin = json.loads((ROOT / "benchmarks/cardinality_baselines.json").read_text())["bitwuzla"]
    folder = DEPS / "bitwuzla"
    folder.mkdir(exist_ok=True)
    archive, binary = folder / "release.zip", folder / "bitwuzla"
    if not archive.is_file():
        with tempfile.NamedTemporaryFile(dir=folder, delete=False) as target:
            temp = Path(target.name)
            try:
                with urllib.request.urlopen(pin["url"], timeout=30) as source:
                    shutil.copyfileobj(source, target)
                target.flush()
                if sha256(temp) != pin["archive_sha256"]:
                    raise ValueError("Bitwuzla release archive digest mismatch")
                temp.replace(archive)
            finally:
                temp.unlink(missing_ok=True)
    if sha256(archive) != pin["archive_sha256"]:
        raise ValueError("Bitwuzla release archive digest mismatch")
    if not binary.is_file():
        with ZipFile(archive) as bundle:
            with bundle.open("Bitwuzla-Linux-x86_64-static/bin/bitwuzla") as source, binary.open("xb") as target:
                shutil.copyfileobj(source, target)
        binary.chmod(0o755)
    if sha256(binary) != pin["binary_sha256"] or capture([str(binary), "--version"]) != pin["version"]:
        raise ValueError("Bitwuzla binary identity mismatch")
    return {**pin, "path": str(binary)}


def pigeonhole(pigeons, holes):
    slots = [[1 + p * holes + h for h in range(holes)] for p in range(pigeons)]
    rows = [(">=", 1, group) for group in slots] + [("<=", 1, group) for group in zip(*slots)]
    return pigeons * holes, rows


def color(vertices, colors, edges):
    rows = [("=", 1, [v * colors + c + 1 for c in range(colors)]) for v in range(vertices)]
    rows += [("<=", 1, [a * colors + c + 1, b * colors + c + 1])
             for a, b in edges for c in range(colors)]
    return vertices * colors, rows


def samples():
    for p, h in ((5, 4), (7, 6), (6, 6)):
        yield f"pigeon-{p}-{h}", *pigeonhole(p, h)
    yield "clique4-color3", *color(4, 3, [(a, b) for a in range(4) for b in range(a + 1, 4)])
    yield "cycle11-color3", *color(11, 3, [(a, (a + 1) % 11) for a in range(11)])
    yield "cycle15-exact", 15, [("=", 1, [a + 1, (a + 1) % 15 + 1]) for a in range(15)]
    lits = [1, -2, 3, -4, 5, 6, -7, 8, -9, 10, 11, -12]
    yield "quota-contradiction", 12, [("<=", 5, lits), (">=", 6, lits)]
    yield "signed-repeat-quota", 12, [("=", 6, [*lits, 2, -2]), ("=", 2, [-1, 1, 3, 6])]


def weighted_rows(first, n, rows, seed):
    rng = random.Random(seed)
    common = []
    witness = {v: bool(rng.getrandbits(1)) for v in range(first, n + 1)}
    for _ in range(rows):
        terms = [(rng.randrange(1, 32768), v * rng.choice((-1, 1)))
                 for v in rng.sample(range(first, n + 1), 18)]
        bound = sum(weight for weight, lit in terms if witness[abs(lit)] == (lit > 0))
        common.append((">=", bound, terms))
    return common


def weighted_samples():
    for n, rows, seed in ((35, 14, 604123), (91, 42, 604129)):
        common = weighted_rows(6, n, rows, seed)
        lower = (">=", 1280, [(1331, 1), (657, 2), (552, 3)])
        upper = ("<=", 1320, [(1331, 1), (441, 4), (277, 5)])
        yield f"weighted-linked-{n}-unsat", n, [lower, upper, *common]
        relaxed = ("<=", 1331, upper[2])
        yield f"weighted-linked-{n}-sat", n, [lower, relaxed, *common]
    yield "weighted-complement-unsat", 3, [(">=", 100, [(50, 1), (50, -1), (20, 2), (10, 3)])]
    yield "weighted-gap-unsat", 3, [("=", 4, [(3, 1), (3, 2), (3, 3)])]
    yield "weighted-signed-repeat", 5, [("=", 19, [(13, 1), (4, -1), (3, 2), (4, 2), (5, -3), (6, 4)])]
    yield "weighted-signed-limit", 2, [("=", 2**63 - 1, [(2**63 - 2, -1), (1, 2)])]


def carry_samples():
    def adder(a, b, incoming, total, outgoing):
        return "=", 3, [(1, a), (1, b), (1, incoming), (1, -total), (2, -outgoing)]

    for count in (9, 32):
        rows = []
        for i in range(count):
            a, b, incoming, total, outgoing = (5 * i + k for k in range(1, 6))
            rows.extend((adder(a, b, incoming, total, outgoing),
                         ("=", 1, [(1, b)]), ("=", 0, [(1, incoming)])))
            if i + 1 != count:
                rows.append(("=", 1, [(1, outgoing), (1, -(5 * (i + 1) + 1))]))
        yield f"carry-linked-{count}-sat", 5 * count, [*rows, ("=", 1, [(1, 5 * count), (1, -1)])]
        yield f"carry-linked-{count}-unsat", 5 * count, [*rows, ("=", 1, [(1, 5 * count), (1, 1)])]

    width = 12
    rows = [("=", 0, [(1, 3 * width + 1)]), ("=", 0, [(1, 4 * width + 1)])]
    target = 1234 + 987
    for i in range(width):
        rows.append(adder(i + 1, width + i + 1, 3 * width + i + 1, 2 * width + i + 1, 3 * width + i + 2))
        rows.append(("=", (target >> i) & 1, [(1, 2 * width + i + 1)]))
    yield "carry-ripple-output", 4 * width + 1, rows
    yield "carry-ordinary-weighted-control", 5, [("=", 4, [(1, 1), (1, 2), (1, 3), (1, -4), (2, -5)])]


def cut_samples():
    base = list(zip((7, 11, 19, 23, 29, 31, 41, 43), (1, -2, 3, 4, -5, 6, 7, -8), strict=True))
    for n, rows, seed, scale in ((8, 0, 642019, 3), (35, 13, 642029, 5), (64, 25, 642037, 7)):
        tails = weighted_rows(9, n, rows, seed)
        scaled = [(weight * scale, lit) for weight, lit in base]
        yield f"cut-scaled-{n}-unsat", n, [(">=", 100 * scale + 1, scaled), ("<=", 100, base), *tails]
        if n <= 35:
            yield f"cut-scaled-{n}-sat", n, [(">=", 10 * scale, scaled), ("<=", 100, base), *tails]
    yield "cut-overflow-sat", 2, [(">=", -(2**63), [(1, -1)]), ("<=", 4, [(1, 2)])]


def smtlib(formula, path, weighted=False):
    variables, constraints = (read_pb if weighted else read_cardinality)(formula)
    with path.open("w") as out:
        print("(set-logic QF_BV)", file=out)
        for var in range(1, variables + 1):
            print(f"(declare-fun x{var} () Bool)", file=out)
        for relation, bound, source in constraints:
            weights = source if weighted else [(1, lit) for lit in source]
            maximum = sum(weight for weight, _ in weights)
            if not 0 <= bound <= maximum:
                answer = relation == (">=" if bound < 0 else "<=")
                print("(assert true)" if answer else "(assert false)", file=out)
                continue
            width = max(1, maximum.bit_length())
            terms = [f"(ite {'x'+str(l) if l > 0 else '(not x'+str(-l)+')'} (_ bv{weight} {width}) (_ bv0 {width}))"
                     for weight, l in weights]
            if not terms:
                terms = ["(_ bv0 1)"]
            while len(terms) > 1:
                terms = [f"(bvadd {a} {b})" for a, b in zip(terms[::2], terms[1::2])] + (
                    [terms[-1]] if len(terms) % 2 else [])
            comparison = {"<=": "bvule", ">=": "bvuge", "=": "="}[relation]
            print(f"(assert ({comparison} {terms[0]} (_ bv{bound} {width})))", file=out)
        print("(check-sat)", file=out)


def trial(mode, formula, folder, tools, external, cpu, weighted=False):
    folder.mkdir()
    start = time.monotonic()
    deadline = start + SOLVER_LIMIT
    record = {"status": "UNKNOWN", "event": None, "checker": None}
    cnf, view, proof = (folder / f"query.{ext}" for ext in ("cnf", "hc", "drat"))
    trace = folder / "query.trace"
    kind = "pb" if weighted else "card"
    if mode == "bitwuzla":
        translated = folder / "query.smt2"
        smtlib(formula, translated, weighted)
        argv = [external["path"], "--produce-models", "--print-model", "--nthreads", "1", "--seed", "0", translated]
        record["translation_seconds"] = time.monotonic() - start
    else:
        argv = [tools["candidate"]["path"], f"--{kind}-input", f"--{kind}={mode}", "--emit-cnf", cnf,
                "--emit-view", view, "--proof", proof]
        if weighted:
            argv += ["--emit-pb-trace", trace]
        argv.append(formula)
    solver, event = stage(argv, folder, "solver", deadline, cpu)
    record.update(solver=solver, wall_seconds=time.monotonic() - start)
    if event or record["wall_seconds"] > SOLVER_LIMIT:
        record["event"] = event or "TIMEOUT"
        return record
    output = read_log(folder, solver["stdout"])
    if mode == "bitwuzla":
        if solver["exit_code"] != 0:
            record["event"] = "SOLVER_ERROR"
            return record
        status = {"sat": "SAT", "unsat": "UNSAT", "unknown": "UNKNOWN"}.get(
            output.splitlines()[0] if output.splitlines() else "")
        record["status"] = status or "UNKNOWN"
        if status == "SAT":
            assignments = re.findall(r"\(define-fun x([0-9]+) \(\) Bool (true|false)\)", output)
            model = {int(var): truth == "true" for var, truth in assignments}
            read = read_pb if weighted else read_cardinality
            valid = weighted_satisfies if weighted else satisfies
            count, rows = read(formula)
            record["event"] = "SOLVED" if len(assignments) == count and set(model) == set(range(1, count + 1)) and (
                valid(rows, model)) else "INVALID_MODEL"
        else:
            record["event"] = {"UNSAT": "UNCERTIFIED_UNSAT", "UNKNOWN": "INCONCLUSIVE"}.get(
                status, "MALFORMED_OUTPUT")
        return record
    try:
        status = read_status(output.splitlines())
    except ValueError:
        record["event"] = "MALFORMED_OUTPUT"
        return record
    record["status"] = status
    if solver["exit_code"] != {"SAT": 10, "UNSAT": 20, "UNKNOWN": 0}[status]:
        record["event"] = "STATUS_EXIT_MISMATCH"
        return record
    if status == "UNKNOWN":
        record["event"] = "INCONCLUSIVE"
        return record
    stderr = read_log(folder, solver["stderr"])
    stats = re.search(r"^c circuit_stats (.*)$", stderr, re.M)
    record["circuit_stats"] = {k: int(v) for k, v in (f.split("=") for f in stats[1].split())} if stats else {}
    checker = "pb.py" if weighted else "cardinality.py"
    check = [sys.executable, ROOT / "tools/validate" / checker, formula]
    if weighted:
        check += ["--trace", trace]
        stats = re.search(r"^c pb_stats (.*)$", stderr, re.M)
        if stats:
            record["pb_stats"] = {k: float(v) for k, v in (f.split("=") for f in stats[1].split())}
    if status == "SAT":
        check += ["--witness", folder / solver["stdout"]]
    else:
        check += ["--cnf", cnf, "--view", view, "--proof", proof, "--cadical", tools["cadical"]["path"],
                  "--drat", tools["drat-trim"]["path"], "--work", folder / "bridge"]
    validated = execute(check, folder, "checker", CHECKER_LIMIT, MEMORY, cpu)
    record["checker"] = validated
    good = validated["exit_code"] == 0 and not validated["timed_out"] and (
        f"s VERIFIED {status}" in read_log(folder, validated["stdout"]).splitlines())
    record["event"] = "SOLVED" if good else "VALIDATION_FAILURE"
    record["artifacts"] = {path.name: sha256(path) for path in (cnf, view, proof, trace) if path.is_file()}
    return record


def report(path, log, experiments, repetitions, modes, label):
    print_lines = [f"# {label}", "",
                   "Times include source conversion. Bitwuzla is an uncertified UNSAT runtime reference.", "",
                   "| Profile | Verified | Reference UNSAT | Timeout | Median certified PAR-2 (s) |",
                   "| --- | ---: | ---: | ---: | ---: |"]
    for mode in modes:
        rows = [r for r in log if r["mode"] == mode]
        counts = Counter(r["event"] for r in rows)
        par = [sum(row["wall_seconds"] if row["event"] == "SOLVED" else 2 * SOLVER_LIMIT
                   for row in rows if row["repeat"] == r) for r in range(repetitions)]
        shown = f"{median(par):.5f}" if mode != "bitwuzla" else "—"
        print_lines.append(f"| {mode} | {counts['SOLVED']}/{len(rows)} | {counts['UNCERTIFIED_UNSAT']} | "
                           f"{counts['TIMEOUT']} | {shown} |")
    print_lines += ["", "| Case | " + " | ".join(modes) + " |", "| --- |" + " ---: |" * len(modes)]
    for case in experiments:
        fields = []
        for mode in modes:
            rows = [r for r in log if r["mode"] == mode and r["case"] == case["id"] and
                    r["event"] in ("SOLVED", "UNCERTIFIED_UNSAT")]
            if not rows:
                fields.append("—")
                continue
            stats = rows[0].get("circuit_stats", {})
            metric = f"{1000 * median(row['wall_seconds'] for row in rows):.3f} ms"
            if stats:
                metric += f", {stats['cnf_clauses']} clauses"
            if any(row["event"] == "UNCERTIFIED_UNSAT" for row in rows):
                metric += "*"
            fields.append(metric)
        print_lines.append("| " + " | ".join([case["id"], *fields]) + " |")
    path.write_text("\n".join(print_lines) + "\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", required=True, type=Path)
    cli.add_argument("--cpu", type=int, required=True)
    cli.add_argument("--repetitions", type=int, default=4)
    cli.add_argument("--core-seconds", type=int, default=384)
    cli.add_argument("--experiment", choices=("cardinality", "weighted", "carry", "cuts"), default="cardinality")
    args = cli.parse_args()
    weighted = args.experiment != "cardinality"
    fixtures, modes, label = {
        "cardinality": (samples, MODES, "M8 signed cardinality source comparison"),
        "weighted": (weighted_samples, WEIGHTED_MODES, "Weighted pseudo-Boolean source comparison"),
        "carry": (carry_samples, CARRY_MODES, "Weighted full-adder carry comparison"),
        "cuts": (cut_samples, CUT_MODES, "Weighted rounded cut comparison"),
    }[args.experiment]
    problems = list(fixtures())
    extension = "pb" if weighted else "card"
    checker = "pb.py" if weighted else "cardinality.py"
    maximum = len(problems) * len(modes) * args.repetitions * SOLVER_LIMIT
    if not 1 <= args.repetitions <= 5 or args.cpu not in os.sched_getaffinity(0) or not maximum <= args.core_seconds <= 900:
        cli.error("invalid CPU, repetitions or solver budget")
    candidate = ROOT / "build/release/hybrid-sat"
    tools, dependencies = artifacts(candidate)
    external = bitwuzla()
    output = args.output.resolve()
    inputs, cases = output / "inputs", output / "cases"
    output.mkdir(parents=True)
    inputs.mkdir()
    cases.mkdir()
    descriptors = []
    for name, variables, rows in problems:
        work = inputs / f"{name}.{extension}"
        with work.open("w") as out:
            print(f"p {extension} {variables} {len(rows)}", file=out)
            for relation, bound, terms in rows:
                print(relation, bound, *([f"{weight}:{lit}" for weight, lit in terms] if weighted else terms),
                      0, file=out)
        digest = sha256(work)
        formula = inputs / f"{digest}.{extension}"
        work.rename(formula)
        descriptors.append({"id": name, "sha256": digest, "path": str(formula.relative_to(output))})
    (output / "run.json").write_text(json.dumps({
        "source": source_identity(tools, candidate), "dependencies": dependencies, "tools": tools,
        "bitwuzla": external, "environment": environment(args.cpu), "argv": sys.argv,
        "cases": descriptors, "worst_case_core_seconds": maximum,
        "checker_sha256": sha256(ROOT / "tools/validate" / checker),
        "experiment": args.experiment, "profiles": modes,
        "limits": {"solver_seconds": SOLVER_LIMIT, "checker_seconds": CHECKER_LIMIT, "memory": MEMORY},
    }, indent=2) + "\n")
    schedule = [(case, mode, rep) for case in descriptors for mode in modes for rep in range(args.repetitions)]
    random.Random(978443).shuffle(schedule)
    print(f"{len(schedule)} trials, at most {maximum:g} core-seconds", flush=True)
    log = []
    with (output / "runs.jsonl").open("x", buffering=1) as raw:
        for index, (case, mode, rep) in enumerate(schedule):
            folder = cases / f"{index:04}"
            row = trial(mode, output / case["path"], folder, tools, external, args.cpu, weighted)
            row.update(case=case["id"], mode=mode, repeat=rep, folder=str(folder.relative_to(output)))
            raw.write(json.dumps(row) + "\n")
            log.append(row)
            if row["event"] not in {"SOLVED", "UNCERTIFIED_UNSAT", "TIMEOUT", "INCONCLUSIVE"}:
                print(mode, case["id"], row["event"], folder, flush=True)
    report(output / "report.md", log, descriptors, args.repetitions, modes, label)
    for case in descriptors:
        if len({row["status"] for row in log if row["case"] == case["id"] and
                row["event"] in {"SOLVED", "UNCERTIFIED_UNSAT"}}) > 1:
            cli.exit(2, f"inconsistent results on {case['id']}\n")
    sys.exit(int(any(row["event"] not in {"SOLVED", "UNCERTIFIED_UNSAT", "TIMEOUT", "INCONCLUSIVE"} for row in log)))
