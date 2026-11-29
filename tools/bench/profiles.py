"""Exact argument vectors and validation policy for the pinned solver builds."""
import re
import signal
import sys

from build_deps import sha256
from process import LOG_AND_PROOF_LIMIT_BYTES, execute
from validate.model import read_status

PARITY = ["--autodisablegauss", "0", "--presimp", "1", "--maxmatrixrows", "100000",
          "--maxmatrixcols", "100000", "--maxnummatrices", "1000000", "--minmatrixrows", "1",
          "--maxxorsize", "12"]
PROFILES = {
    "candidate": ("candidate", "drat"),
    "cadical": ("cadical", "drat"),
    "cadical-full": ("cadical", "drat"),
    "cadical-full-stats": ("cadical", "drat"),
    "cadical-nochrono-stats": ("cadical", "drat"),
    "kissat": ("kissat", "drat"),
    "cms-default": ("cryptominisat", "xlrup"),
    "cms-parity": ("cryptominisat", "xlrup"),
    "cms-native": ("cryptominisat", "xlrup"),
}
CNF_RECOVERY = {f"cnf-circuit-{mode}": mode for mode in ("off", "word", "wide", "xor", "mux", "cone")}
PROFILES.update({profile: ("candidate", "drat") for profile in CNF_RECOVERY})
XOR_MODES = {f"xor-{mode}": mode for mode in ("off", "extract", "root", "rebuild", "trail", "pivot",
                                           "pivot-sparse", "pivot-auto")}
XOR_MODES.update({f"xor-native-{mode}": mode for mode in ("off", "root", "trail", "pivot", "pivot-sparse", "pivot-auto")})
PROFILES.update({profile: ("candidate", "xor") for profile in XOR_MODES})
SPLIT_XOR = {f"{name}-split": XOR_MODES[name] for name in
             ("xor-root", "xor-pivot", "xor-native-root", "xor-native-pivot")}
PROFILES.update({profile: ("candidate", "xor") for profile in SPLIT_XOR})
BINARY_XOR = {f"{name}-binary": XOR_MODES[name] for name in
              ("xor-trail", "xor-pivot", "xor-native-trail", "xor-native-pivot")}
PROFILES.update({profile: ("candidate", "xor") for profile in BINARY_XOR})
PROFILES["adaptive-xor-binary"] = ("candidate", "component")
PROFILES["adaptive-structured"] = ("candidate", "component")
PROFILES["adaptive-structured-gated"] = ("candidate", "component")
DECOMPOSE = {"decomp-exact": "exact", "decomp-symbolic": "symbolic"}
PROFILES.update({profile: ("candidate", "component") for profile in DECOMPOSE})
SEPARATOR = {"separator-flat": "off", "separator-symbolic": "symbolic", "separator-conditioned": "separator"}
CACHED = {"cache-flat": "off", "cache-symbolic": "symbolic", "cache-model": "cached"}
CACHED_NORMALIZED = {"cache-normalized": "cached-normalized"}
CONDITIONED = {"cache-normalized-plain": "cached-normalized", "conditioned-components": "conditioned-components"}
FRONTIER = {"frontier-flat": "off", "frontier-symbolic": "symbolic", "frontier-dp": "frontier"}
SYMMETRY = {"symmetry-flat": "off", "symmetry-swaps": "symmetry"}
ABSTRACTION = {"abstraction-flat": "off", "abstraction-symbolic": "symbolic", "abstraction-refine": "abstraction"}
CUBES = {"cubes-flat": "off", "cubes-separator": "separator", "cubes-lookahead": "cubes"}
STRUCTURAL = {**SEPARATOR, **CACHED, **CACHED_NORMALIZED, **CONDITIONED, **FRONTIER, **SYMMETRY, **ABSTRACTION, **CUBES}
PROFILES.update({profile: ("candidate", "component") for profile in STRUCTURAL})
BRANCHING = {"branching-cdcl": "cdcl", "branching-algebraic": "algebraic"}
PROFILES.update({profile: ("candidate", "xor") for profile in BRANCHING})
LOCAL_SEARCH = {f"walk-{mode}": mode for mode in ("backend", "disabled", "initial-small", "initial-large", "adaptive")}
PROFILES.update({profile: ("candidate", "drat") for profile in LOCAL_SEARCH})
PROBING = {"probe-backend": (), "probe-disabled": ("--probe=0",), "probe-more": ("--probeeffort=128",)}
PROFILES.update({profile: ("cadical", "drat") for profile in PROBING})
POLICY = {f"policy-{mode}": mode for mode in ("off", "fixed", "always", "adaptive")}
PROFILES.update({profile: ("candidate", "component") for profile in POLICY})
PROOF_POLICY = {"adaptive-xor-chrono": ("xor", "backend"),
                "adaptive-auto-nochrono": ("auto", "off"),
                "adaptive-auto": ("auto", "backend")}
PROFILES.update({profile: ("candidate", "component") for profile in PROOF_POLICY})
PROOF_CONTROLS = ("policy-adaptive", *PROOF_POLICY)
CONFIGS = {
    "baselines": ("candidate", "cadical", "kissat", "cms-default", "cms-parity"),
    "native": ("cms-native",),
    "xor": ("xor-off", "xor-extract", "xor-root", "xor-rebuild", "xor-trail", "kissat", "cms-parity"),
    "xor-native": ("xor-native-off", "xor-native-root", "xor-native-trail", "cms-native"),
    "components": ("xor-off", "xor-root", "decomp-exact", "decomp-symbolic", "kissat", "cms-parity"),
    "components-native": ("xor-native-off", "xor-native-root", "decomp-exact", "decomp-symbolic", "cms-native"),
    "separator": tuple(SEPARATOR),
    "component-cache": tuple(CACHED),
    "component-cache-normalized": (*CACHED, *CACHED_NORMALIZED),
    "component-conditioning": tuple(CONDITIONED),
    "frontier": tuple(FRONTIER),
    "symmetry": tuple(SYMMETRY),
    "abstraction": tuple(ABSTRACTION),
    "cube-and-conquer": tuple(CUBES),
    "algebraic-branching": tuple(BRANCHING),
    "local-search": ("walk-backend", "walk-disabled", "walk-initial-small", "walk-initial-large"),
    "local-search-gate": ("walk-backend", "walk-initial-small", "walk-adaptive"),
    "failed-literal": tuple(PROBING),
    "policy": (*POLICY, "kissat", "cms-parity"),
    "policy-native": (*POLICY, "cms-native"),
    "frozen-cnf": ("policy-adaptive", "candidate", "cadical", "kissat", "cms-default", "cms-parity"),
    "frozen-native": ("policy-adaptive", "xor-native-off", "cms-native"),
    "public-cnf": ("policy-adaptive", "candidate", "cadical-full", "kissat", "cms-parity"),
    "public-structured": ("policy-adaptive", "adaptive-structured-gated", "candidate", "cadical-full",
                          "kissat", "cms-parity"),
    "proof-policy": (*PROOF_CONTROLS, "candidate"),
    "proof-policy-native": (*PROOF_CONTROLS, "xor-native-off"),
    "pivot": ("xor-rebuild", "xor-trail", "xor-pivot", "kissat", "cms-parity"),
    "pivot-native": ("xor-native-root", "xor-native-trail", "xor-native-pivot", "cms-native"),
    "pivot-index": ("xor-pivot", "xor-pivot-sparse", "xor-pivot-auto", "cms-parity"),
    "pivot-index-native": ("xor-native-pivot", "xor-native-pivot-sparse", "xor-native-pivot-auto", "cms-native"),
    "xor-split": ("xor-root", "xor-root-split", "xor-pivot", "xor-pivot-split", "cms-parity"),
    "xor-split-native": ("xor-native-root", "xor-native-root-split", "xor-native-pivot",
                         "xor-native-pivot-split", "cms-native"),
    "proof-encoding": ("xor-trail", "xor-trail-binary", "xor-pivot", "xor-pivot-binary"),
    "proof-encoding-native": ("xor-native-trail", "xor-native-trail-binary",
                              "xor-native-pivot", "xor-native-pivot-binary"),
    "proof-encoding-public": ("policy-adaptive", "adaptive-xor-binary"),
    "structured": ("adaptive-auto", "adaptive-structured", "xor-pivot-split", "cms-parity"),
    "structured-native": ("adaptive-auto", "adaptive-structured", "xor-native-pivot-split", "cms-native"),
}
MEMORY_ERROR = re.compile(r"bad_alloc|MemoryError|out[- ]of[- ]memory|memory allocation error|"
                          r"cannot allocate memory|memory exhausted|memory limit", re.I)


def solver_argv(profile, artifacts, formula, proof, diagnostic=False, native=False, extra_flags=()):
    tool, _ = PROFILES[profile]
    exe = artifacts[tool]["path"]
    if tool == "candidate":
        flags = []
        if profile in CNF_RECOVERY:
            flags.append(f"--cnf-circuit={CNF_RECOVERY[profile]}")
        if profile in XOR_MODES:
            flags.extend([f"--xor={XOR_MODES[profile]}", "--proof-format=xor"])
        if profile in SPLIT_XOR:
            flags.extend([f"--xor={SPLIT_XOR[profile]}", "--xor-split=root", "--proof-format=xor"])
        if profile in BINARY_XOR:
            flags.extend([f"--xor={BINARY_XOR[profile]}", "--proof-format=xor-binary"])
        if profile == "adaptive-xor-binary":
            flags.extend(["--policy=adaptive", "--proof-format=xor-binary"])
        if profile in {"adaptive-structured", "adaptive-structured-gated"}:
            flags.extend(["--policy=adaptive-pivot", "--proof-format=auto-binary", "--xor-split=root",
                          "--cdcl-chrono=backend"])
        if profile == "adaptive-structured-gated":
            flags.append("--local-search=adaptive")
        if profile in DECOMPOSE:
            flags.extend([f"--decompose={DECOMPOSE[profile]}", "--xor=root", "--proof-format=xor"])
        if profile in STRUCTURAL:
            flags.extend([f"--decompose={STRUCTURAL[profile]}", "--xor=pivot", "--proof-format=xor-binary"])
        if profile in CONDITIONED:
            flags.append("--xor=off")
        if profile in BRANCHING:
            flags.extend([f"--branching={BRANCHING[profile]}", "--xor=pivot", "--proof-format=xor-binary"])
        if profile in LOCAL_SEARCH:
            flags.extend([f"--local-search={LOCAL_SEARCH[profile]}", "--cdcl-chrono=backend"])
        if profile in POLICY:
            flags.extend([f"--policy={POLICY[profile]}", "--proof-format=xor"])
        if profile in PROOF_POLICY:
            proof_mode, chrono = PROOF_POLICY[profile]
            flags.extend(["--policy=adaptive", f"--proof-format={proof_mode}", f"--cdcl-chrono={chrono}"])
        if native:
            flags.append("--native-xor")
        return [exe, *flags, *extra_flags, "--proof", proof, formula]
    if extra_flags:
        raise ValueError("extra experiment flags require a hybrid solver profile")
    if tool in {"cadical", "kissat"}:
        witness = ["--modelalllits=1"] if profile in {"cadical-full", "cadical-full-stats"} or profile in PROBING else []
        diagnostics = ["--stats=3"] if profile in ("cadical-full-stats", "cadical-nochrono-stats") else ["-q"]
        chrono = ["--chrono=0"] if profile == "cadical-nochrono-stats" else []
        return [exe, *diagnostics, *witness, *chrono, *PROBING.get(profile, ()), formula, proof]
    options = PARITY if profile in {"cms-parity", "cms-native"} else []
    return [exe, "--threads", "1", "--verb", "2" if diagnostic else "0",
            "--xlrup", "2", *options, formula, proof]


def read_log(directory, name):
    return (directory / name).read_text(encoding="utf-8", errors="replace")


def failure_kind(proc, stdout, stderr):
    if proc["launch_error"]:
        return "LAUNCH_ERROR"
    if proc["timed_out"] or proc["exit_code"] == -signal.SIGXCPU:
        return "TIMEOUT"
    if proc["exit_code"] == -signal.SIGXFSZ:
        return "FILE_LIMIT"
    if MEMORY_ERROR.search(stderr + "\n" + stdout):
        return "MEMORY_FAILURE"
    if proc["exit_code"] < 0:
        return "CRASH"
    return None


def checker_result(answer, proof_format, artifacts, formula, proof, directory, limits, native):
    cake_heap = limits.get("cake_heap_mib", 512)
    cake_stack = limits.get("cake_stack_mib", 128)
    if answer == "SAT":
        checker = artifacts["model_checker"]
        argv = [sys.executable, checker["path"]]
        if native:
            argv.append("--native-xor")
        argv.extend([formula, directory / "solver.stdout"])
        accept = "s VERIFIED SAT"
        reject = "s REJECTED"
    elif proof_format == "drat":
        checker = artifacts["drat-trim"]
        argv = [checker["path"], formula, proof]
        accept = "s VERIFIED"
        reject = "s NOT VERIFIED"
    elif proof_format == "component":
        checker = artifacts["component_checker"]
        argv = [sys.executable, checker["path"], formula, "--proof", proof,
                "--drat", artifacts["drat-trim"]["path"], "--cake", artifacts["cake_xlrup"]["path"]]
        if "share_checker" in artifacts:
            argv.extend(["--share-checker", artifacts["share_checker"]["path"]])
        if native:
            argv.append("--native-xor")
        accept = "s VERIFIED UNSAT"
        reject = "s REJECTED"
    elif proof_format == "xor":
        checker = artifacts["xor_checker"]
        argv = [sys.executable, checker["path"], "--cake", artifacts["cake_xlrup"]["path"]]
        if native:
            argv.append("--native-xor")
        argv.extend([formula, proof])
        accept = "s VERIFIED UNSAT"
        reject = "s REJECTED"
    else:
        checker = artifacts["cake_xlrup"]
        argv = [checker["path"], f"--CML_HEAP_SIZE={cake_heap}", f"--CML_STACK_SIZE={cake_stack}", formula, proof]
        accept = "s VERIFIED UNSAT"
        reject = None
    if answer == "UNSAT" and not proof.is_file():
        return {"status": "UNVERIFIED", "detail": "MISSING_PROOF", "checker": checker, "process": None}

    checker_env = {"SAT_CHECKER_CHILD_SECONDS": str(limits["checker_wall_seconds"]),
                   "SAT_CAKE_HEAP_MIB": str(cake_heap), "SAT_CAKE_STACK_MIB": str(cake_stack)}
    proc = execute(argv, directory, "checker", limits["checker_wall_seconds"],
                   limits["memory_bytes"], limits["cpu"], file_bytes=limits.get("file_bytes", LOG_AND_PROOF_LIMIT_BYTES),
                   env=checker_env if limits.get("extended_checker") else None)
    output = read_log(directory, proc["stdout"])
    errors = read_log(directory, proc["stderr"])
    lines = {line.strip() for line in output.splitlines()}
    failed = failure_kind(proc, output, errors)
    validation = {"status": "UNVERIFIED", "detail": failed or "CHECKER_ERROR",
                  "checker": checker, "process": proc}
    if failed:
        return validation
    # On input-unit propagation DRAT-trim prints VERIFIED but exits 1 at this pin.
    trivial_drat = (answer == "UNSAT" and proof_format == "drat"
                    and proc["exit_code"] == 1 and "c trivial UNSAT" in lines)
    if accept in lines and (proc["exit_code"] == 0 or trivial_drat) and reject not in lines:
        validation.update(status="VERIFIED", detail=None)
    elif reject in lines or (answer == "UNSAT" and proof_format == "xlrup"
                             and "empty clause not derived" in output + errors):
        incomplete = answer == "SAT" and any(line.startswith("c INCOMPLETE_MODEL ") for line in lines)
        reason = "INCOMPLETE_MODEL" if incomplete else ("INVALID_MODEL" if answer == "SAT" else "INVALID_PROOF")
        validation.update(status="REJECTED", detail=reason)
    return validation


def run_case(profile, artifacts, formula, directory, limits, native=False, diagnostic=False,
             expected=None, extra_flags=()):
    directory.mkdir(parents=True)
    tool, proof_format = PROFILES[profile]
    proof = directory / f"proof.{proof_format}"
    proc = execute(solver_argv(profile, artifacts, formula, proof, diagnostic, native, extra_flags), directory, "solver",
                   limits["solver_wall_seconds"], limits["memory_bytes"], limits["cpu"],
                   file_bytes=limits.get("file_bytes", LOG_AND_PROOF_LIMIT_BYTES))
    stdout = read_log(directory, proc["stdout"])
    stderr = read_log(directory, proc["stderr"])
    phases = re.search(r"^c phase_seconds (.*)$", stderr, re.M) if tool == "candidate" else None
    xor = re.search(r"^c xor_stats (.*)$", stderr, re.M) if tool == "candidate" else None
    affine = re.search(r"^c affine_reduction (.*)$", stderr, re.M) if tool == "candidate" else None
    xor_components = re.findall(r"^c xor_component (.*)$", stderr, re.M) if tool == "candidate" else []
    part = re.search(r"^c component_stats (.*)$", stderr, re.M) if tool == "candidate" else None
    sharing = re.search(r"^c sharing_stats (.*)$", stderr, re.M) if tool == "candidate" else None
    recovery = re.search(r"^c recovered_circuit (.*)$", stderr, re.M) if tool == "candidate" else None
    progress = re.search(r"^c progress_stats (.*)$", stderr, re.M) if tool == "candidate" else None
    policy = re.search(r"^c policy_stats (.*)$", stderr, re.M) if tool == "candidate" else None
    proof_stats = re.search(r"^c proof_stats (.*)$", stderr, re.M) if tool == "candidate" else None
    cdcl = re.search(r"^c cdcl_stats (.*)$", stderr, re.M) if tool == "candidate" else None
    timing = re.search(r"^c timing (.*)$", stderr, re.M) if tool == "candidate" else None
    backend_calls = re.findall(r"^c cdcl_call (.*)$", stderr, re.M) if tool == "candidate" else []
    counters = cdcl[1].split() if cdcl else ()
    values = dict(item.split("=") for item in counters)
    if profile in ("cadical-full-stats", "cadical-nochrono-stats"):
        values = dict(re.findall(r"^c (conflicts|decisions|propagations|restart):\s+(\d+)", stdout, re.M))
    row = {
        "policy_stats": dict(item.split("=") for item in policy[1].split()) if policy else None,
        "proof_stats": dict(item.split("=") for item in proof_stats[1].split()) if proof_stats else None,
        "component_stats": {k: int(v) for k, v in (item.split("=") for item in part[1].split())}
        if part else None,
        "sharing_stats": {k: int(v) for k, v in (item.split("=") for item in sharing[1].split())}
        if sharing else None,
        "recovery_stats": {k: int(v) for k, v in (item.split("=") for item in recovery[1].split())}
        if recovery else None,
        "progress_stats": dict(item.split("=") for item in progress[1].split()) if progress else None,
        "cdcl_stats": {key: int(value) for key, value in values.items()} or None,
        "cdcl_calls": [{key: int(value) for key, value in (item.split("=") for item in call.split())}
                       for call in backend_calls],
        "xor_stats": {k: int(v) for k, v in (item.split("=") for item in xor[1].split())}
        if xor else None,
        "xor_components": [{k: int(v) for k, v in (item.split("=") for item in line.split())}
                           for line in xor_components],
        "affine_reduction": {k: int(v) for k, v in (item.split("=") for item in affine[1].split())}
        if affine else None,
        "profile": profile, "solver": artifacts[tool], "thread_count": 1, "solver_seed": 0,
        "status": "UNKNOWN", "event": failure_kind(proc, stdout, stderr), "process": proc,
        "phase_seconds": {k: float(v) for k, v in (item.split("=") for item in phases[1].split())}
        if phases else None,
        "phase_seconds_unavailable_reason": None if phases else "no comparable phase instrumentation",
        "timing": (dict(item.split("=") for item in timing[1].split()) if timing else None),
        "proof": {"format": proof_format, "path": proof.name, "bytes": proof.stat().st_size,
                  "sha256": sha256(proof)} if proof.is_file() else None,
        "validation": {"status": "UNVERIFIED", "detail": "NO_SOLVER_ANSWER", "checker": None, "process": None},
    }
    if row["event"]:
        return row
    try:
        status = read_status(stdout.splitlines())
    except ValueError:
        row["event"] = "SOLVER_ERROR" if proc["exit_code"] not in (0, 10, 20) else "MALFORMED_OUTPUT"
        return row
    if proc["exit_code"] != {"SAT": 10, "UNSAT": 20, "UNKNOWN": 0}[status]:
        row["event"] = "STATUS_EXIT_MISMATCH"
        return row
    row["status"] = status
    if status == "UNKNOWN":
        row["event"] = "INCONCLUSIVE"
        return row
    row["validation"] = checker_result(status, proof_format, artifacts, formula, proof, directory,
                                       limits, native)
    if expected is not None and status != expected:
        row["event"] = "WRONG_ANSWER"
    elif row["validation"]["detail"] == "INVALID_MODEL":
        row["event"] = "WRONG_ANSWER"
    elif row["validation"]["status"] != "VERIFIED":
        row["event"] = "VALIDATION_FAILURE"
    else:
        row["event"] = "SOLVED"
    return row
