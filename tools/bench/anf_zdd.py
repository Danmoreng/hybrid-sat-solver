"""Compare explicit Boolean polynomial terms and zero-suppressed decision diagrams."""
import argparse
from collections import Counter
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path
import random
from statistics import median
import sys
import time

from anf_cases import dense_quadratic
from process import execute

ROOT = Path(__file__).resolve().parents[2]
CASES = ("product-8", "product-12", "product-16", "sparse-mq-12", "sparse-mq-24")
PROFILES = ("terms", "zdd-interleaved", "zdd-grouped")
LIMIT = 2.0
MEMORY = 384 * 1024**2
MAX_NODES = 100000
MAX_TERMS = 240000
MAX_CACHE = 32768


class Limit(Exception):
    pass


def fixture(name):
    size = int(name.rsplit("-", 1)[1])
    if name.startswith("product-"):
        source = [(1 << (2 * index), 1 << (2 * index + 1)) for index in range(size)]
        stages = [("multiply", 0 if i == 1 else size + i - 2, i) for i in range(1, size)]
        stages.append(("add", 2 * size - 2, 2 * size - 3))
        variables = 2 * size
    else:
        source = []
        for row in dense_quadratic(size, 20, 299113 + size, True):
            source.append(tuple(sum(1 << int(word[1:]) for word in term.split("*")) if term != "1" else 0
                                for term in row.split(" + ")))
        start = len(source)
        source.extend((1 << var,) for var in range(size))
        stages = []
        rng = random.Random(267960 + size)
        for _ in range(144):
            a, b = rng.sample(range(start), 2)
            var = start + rng.randrange(size)
            idx = len(source) + len(stages)
            stages.extend([("multiply", a, var), ("multiply", b, var), ("add", idx, idx + 1)])
        variables = size
    return source, stages, variables


def explicit_product(a, b):
    result = set()
    for left in a:
        for right in b:
            monomial = left | right
            if monomial in result:
                result.remove(monomial)
            else:
                result.add(monomial)
            if len(result) > MAX_TERMS:
                raise Limit
    return result


class Zdd:
    def __init__(self, order):
        self.order = {variable: rank for rank, variable in enumerate(order)}
        self.nodes = [None, None]
        self.unique = {}
        self.add = lru_cache(maxsize=MAX_CACHE)(self.add)
        self.multiply = lru_cache(maxsize=MAX_CACHE)(self.multiply)

    def node(self, var, absent, present):
        if present == 0:
            return absent
        key = (var, absent, present)
        if key not in self.unique:
            if len(self.nodes) >= MAX_NODES:
                raise Limit
            self.unique[key] = len(self.nodes)
            self.nodes.append(key)
        return self.unique[key]

    def head(self, a, b):
        candidates = [self.nodes[index][0] for index in (a, b) if index > 1]
        return min(candidates, key=self.order.__getitem__)

    def split(self, root, var):
        if root > 1 and self.nodes[root][0] == var:
            return self.nodes[root][1:]
        return root, 0

    def add(self, a, b):
        if a > b:
            return self.add(b, a)
        if a == b:
            return 0
        if a == 0:
            return b
        var = self.head(a, b)
        a0, a1 = self.split(a, var)
        b0, b1 = self.split(b, var)
        return self.node(var, self.add(a0, b0), self.add(a1, b1))

    def multiply(self, a, b):
        if a > b:
            return self.multiply(b, a)
        if not a or a == b:
            return a
        if a == 1:
            return b
        var = self.head(a, b)
        a0, a1 = self.split(a, var)
        b0, b1 = self.split(b, var)
        without = self.multiply(a0, b0)
        with_var = self.add(self.add(self.multiply(a1, b0), self.multiply(a0, b1)), self.multiply(a1, b1))
        return self.node(var, without, with_var)

    def build(self, row):
        result = 0
        for mask in row:
            choices = sorted((v for v in self.order if mask >> v & 1), key=self.order.__getitem__, reverse=True)
            term = 1
            for var in choices:
                term = self.node(var, 0, term)
            result = self.add(result, term)
        return result

    def expand(self, root, mask=0):
        if root == 1:
            yield mask
        elif root:
            var, absent, present = self.nodes[root]
            yield from self.expand(absent, mask)
            yield from self.expand(present, mask | (1 << var))


def checksum(rows):
    digest = sha256()
    for row in rows:
        terms = sorted(row)
        digest.update(len(terms).to_bytes(4, "little"))
        for mask in terms:
            digest.update(mask.to_bytes(4, "little"))
    return digest.hexdigest()


def reference(source, stages):
    rows = list(source)
    for op, left, right in stages:
        a, b = rows[left], rows[right]
        if op == "add":
            counts = Counter((*a, *b))
        else:
            counts = Counter(x | y for x in a for y in b)
        rows.append(tuple(term for term, count in counts.items() if count % 2))
    return checksum(rows)


def worker(profile, case):
    source, stages, variables = fixture(case)
    begin = time.perf_counter_ns()
    store = None
    try:
        if profile == "terms":
            rows = list(map(set, source))
            terms = sum(map(len, rows))
            for op, left, right in stages:
                a, b = rows[left], rows[right]
                result = a ^ b if op == "add" else a.copy() if a == b else explicit_product(a, b)
                terms += len(result)
                if terms > MAX_TERMS:
                    raise Limit
                rows.append(result)
            storage = {"terms": terms}
            expanded = rows
        else:
            order = list(range(variables))
            if profile == "zdd-grouped":
                order = order[::2] + order[1::2]
            store = Zdd(order)
            rows = [store.build(row) for row in source]
            for op, left, right in stages:
                operation = store.add if op == "add" else store.multiply
                rows.append(operation(rows[left], rows[right]))
            storage = {"nodes": len(store.nodes) - 2,
                       "cache_entries": store.add.cache_info().currsize + store.multiply.cache_info().currsize}
            expanded = (store.expand(row) for row in rows)
    except Limit:
        return {"status": "INCONCLUSIVE", "kernel_ns": time.perf_counter_ns() - begin}
    kernel = time.perf_counter_ns() - begin
    digest = checksum(expanded)
    return {"status": "COMPUTED", "kernel_ns": kernel, "expansion_ns": time.perf_counter_ns() - begin - kernel,
            "sha256": digest, **storage}


def run(args):
    budget = len(CASES) * len(PROFILES) * args.repetitions * LIMIT
    if (args.cpu not in os.sched_getaffinity(0) or not 1 <= args.repetitions <= 7
            or budget > args.core_seconds or args.core_seconds > 900):
        raise ValueError("invalid affinity, repetitions or solver core-seconds")
    args.output.mkdir(parents=True)
    expected = {}
    for name in CASES:
        source, stages, _ = fixture(name)
        expected[name] = reference(source, stages)
    script = Path(__file__).resolve()
    (args.output / "run.json").write_text(json.dumps({
        "argv": sys.argv, "python": sys.version, "cpu": args.cpu, "reference_sha256": expected,
        "source_sha256": {str(path.relative_to(ROOT)): sha256(path.read_bytes()).hexdigest()
                          for path in (script, script.with_name("anf_cases.py"), script.with_name("process.py"))},
        "limits": {"wall": LIMIT, "memory": MEMORY, "nodes": MAX_NODES, "terms": MAX_TERMS,
                   "cache_per_op": MAX_CACHE, "core_seconds": budget},
    }, indent=2) + "\n")
    schedule = [(name, profile, repeat) for name in CASES for profile in PROFILES for repeat in range(args.repetitions)]
    random.Random(299121).shuffle(schedule)
    rows = []
    with (args.output / "runs.jsonl").open("x", buffering=1) as log:
        for index, (name, profile, repeat) in enumerate(schedule):
            proc = execute([sys.executable, script, "--worker", profile, name], args.output, f"{index:04}",
                           LIMIT, MEMORY, args.cpu)
            result = {}
            if proc["timed_out"]:
                status = "TIMEOUT"
            elif proc["exit_code"]:
                status = "PROCESS_FAILURE"
            else:
                result = json.loads((args.output / proc["stdout"]).read_text())
                status = result["status"]
                if status == "COMPUTED":
                    status = "VERIFIED" if result["sha256"] == expected[name] else "MISMATCH"
            row = dict(case=name, profile=profile, repeat=repeat, event=status, process=proc, **result)
            rows.append(row)
            log.write(json.dumps(row) + "\n")
    lines = ["# ANF representation results", "", "| Case | Profile | Verified | Kernel (ms) | Retained | Expand + hash (ms) |",
             "| --- | --- | ---: | ---: | ---: | ---: |"]
    for name in CASES:
        for profile in PROFILES:
            verified = [r for r in rows if r["case"] == name and r["profile"] == profile and r["event"] == "VERIFIED"]
            measures = ["—"] * 3
            if verified:
                measures = [f"{median(r['kernel_ns'] for r in verified) / 1e6:.3f}",
                            str(verified[0].get("nodes", verified[0].get("terms"))),
                            f"{median(r['expansion_ns'] for r in verified) / 1e6:.3f}"]
            lines.append("| " + " | ".join([name, profile, f"{len(verified)}/{args.repetitions}", *measures]) + " |")
    (args.output / "report.md").write_text("\n".join(lines) + "\n")
    return int(any(row["event"] not in {"VERIFIED", "INCONCLUSIVE", "TIMEOUT"} for row in rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", nargs=2)
    parser.add_argument("--cpu", type=int, default=min(os.sched_getaffinity(0)))
    parser.add_argument("--repetitions", type=int, default=4)
    parser.add_argument("--core-seconds", type=int, default=120)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.worker:
        profile, name = args.worker
        if profile not in PROFILES or name not in CASES:
            parser.error("unknown representation or fixture")
        print(json.dumps(worker(profile, name)))
    else:
        if args.output is None:
            parser.error("--output is required")
        raise SystemExit(run(args))
