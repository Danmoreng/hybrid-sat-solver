"""Export portable trial rows and frozen input identities from a complete M12 run."""
import argparse
from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path
import shutil


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def csv_file(path, rows):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def load_rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def export(root, target):
    frozen = read_json(root / "freeze.json")
    outcomes = read_json(root / "execution.json")
    if set(outcomes) != {"analogue", "native", "circuits", "kernel", "sat2026"}:
        raise ValueError("incomplete execution record")
    target.mkdir(parents=True, exist_ok=True)
    trials, inputs = [], []
    for lane in ("analogue", "native", "circuits", "sat2026"):
        directory = root / lane
        circuit = lane == "circuits"
        run = read_json(directory / "run.json")
        spec = frozen["plan"][lane]
        rows = load_rows(directory / "runs.jsonl")
        if circuit:
            instances = {row["id"]: row for row in run["inputs"]}
            reps = spec["repetitions"]
            profiles = ("off", "hash", "rewrite", "sweep", "abc")
            timeout = run["limits"]["solver_seconds"]
        else:
            instances = {row["instance_id"]: row for row in read_json(directory / "instances.json")["instances"]}
            reps = run["repetitions"]
            profiles = run["profiles"]
            timeout = run["limits"]["solver_wall_seconds"]
        keys = [(row["instance"], row["profile"], row["repeat"] if circuit else row["repetition"] - 1)
                for row in rows]
        expected = {(name, profile, rep) for name in instances for profile in profiles for rep in range(reps)}
        if len(keys) != len(expected) or set(keys) != expected:
            raise ValueError(f"incomplete or duplicate rows in {lane}")
        for name, source in instances.items():
            if circuit:
                source_hash = sha256(json.dumps(
                    {"query": source["query"], "sources": sorted(file["sha256"] for file in source["inputs"].values())},
                    sort_keys=True).encode()).hexdigest()
                hashes = source["inputs"]
                formula_hash = hashes["left.aag"]["sha256"]
                original_hash = hashes.get("right.aag", {}).get("sha256")
                family = source["family"]
            else:
                source_hash = source["original_source_sha256"]
                formula_hash = source["sha256"]
                original_hash = None
                family = source["source_family"]
            inputs.append(dict(lane=lane, case=name, family=family, input_sha256=formula_hash,
                               paired_circuit_sha256=original_hash, source_sha256=source_hash))
        for row in rows:
            checker = (row.get("validation") or {}).get("process") or {}
            processes = row["stages"] if circuit else [row["process"]]
            wall = row["wall_seconds"] if circuit else row["process"]["wall_seconds"]
            cpu = sum(p["cpu_seconds"] or 0 for p in processes)
            peak = max((p["peak_rss_kib"] or 0 for p in processes), default=0)
            answer = row["status"]
            verified = row["event"] == "SOLVED"
            proof = row["proof_bytes"] if circuit else (row.get("proof") or {}).get("bytes")
            phases = row.get("phase_seconds") or {}
            trials.append(dict(lane=lane, case=row["instance"], profile=row["profile"],
                               repetition=row["repeat"] + 1 if circuit else row["repetition"],
                               status=answer, event=row["event"], limit_seconds=timeout,
                               solver_wall_seconds=wall, solver_cpu_seconds=cpu, solver_peak_rss_kib=peak,
                               proof_bytes=proof, checker_wall_seconds=checker.get("wall_seconds"),
                               parser_seconds=phases.get("parse"), selector_seconds=phases.get("selector"),
                               algebra_seconds=phases.get("algebra"),
                               proof_inclusive_solve_seconds=phases.get("solve_and_proof_close"),
                               par2_seconds=wall if verified else 2 * timeout,
                               log_path=f"{lane}/{row.get('folder') or row.get('log_directory')}"))
    csv_file(target / "solver-trials.csv", trials)
    csv_file(target / "input-identities.csv", inputs)
    shutil.copyfile(root / "kernel/kernel.stdout", target / "gf2-batches.csv")
    print(dict(Counter((row["lane"], row["event"]) for row in trials)))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--run-dir", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    export(args.run_dir, args.output)


if __name__ == "__main__":
    main()
