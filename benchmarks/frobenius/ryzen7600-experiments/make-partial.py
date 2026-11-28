"""Reproduce the M36 partial-CNF control from the verified public k08 base."""
import hashlib
import json
from pathlib import Path
import sys

out = Path(sys.argv[1])
sample = json.loads((out / "rebuilt-fast/run.json").read_text())
base, = [row for row in sample["cases"] if row["id"] == "k08"]
source = Path(base["path"])
assert hashlib.sha256(source.read_bytes()).hexdigest() == base["unpacked_sha256"]
lines = source.read_text(encoding="ascii").splitlines()
index, = [i for i, line in enumerate(lines) if line.startswith("p cnf ")]
variables, clauses = map(int, lines[index].split()[2:])
extra = (7 * clauses + 99) // 100
lines[index] = f"p cnf {variables + 3 * extra} {clauses + extra}"
for variable in range(variables + 1, variables + 3 * extra, 3):
    lines.append(f"{variable} {variable + 1} {variable + 2} 0")
target = out / "m36-k08-partial.cnf"
target.write_text("\n".join(lines) + "\n", encoding="ascii")
row = dict(base, id="k08-partial", path=str(target), unrelated_clauses=extra,
           unpacked_sha256=hashlib.sha256(target.read_bytes()).hexdigest())
(out / "m36-partial.json").write_text(json.dumps([row], indent=2) + "\n")
