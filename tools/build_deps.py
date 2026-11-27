"""Fetch pinned upstream sources and build the local solver and checker binaries."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
DEPS = ROOT / ".deps"
SOURCES = DEPS / "src"
LOCK = ROOT / "dependencies.lock.json"
ARTIFACTS = {
    "cadical": ("cadical", "build/cadical"),
    "cadical_release_library": ("cadical", "build/libcadical.a"),
    "cadical_sanitizer_library": ("cadical", "build-sanitize/libcadical.a"),
    "kissat": ("kissat", "build/kissat"),
    "cryptominisat": ("cryptominisat", "build/cryptominisat5"),
    "drat-trim": ("drat-trim", "drat-trim"),
    "cake_xlrup": ("frat-xor", "cake_xlrup/cake_xlrup"),
    "abc": ("abc", "abc"),
}


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def capture(argv, cwd=ROOT, env=None):
    return subprocess.check_output(argv, cwd=cwd, env=env, text=True).strip()


def verify_source(path, commit):
    if capture(["git", "rev-parse", "HEAD"], path) != commit:
        raise RuntimeError(f"{path} is at the wrong revision")
    if capture(["git", "status", "--porcelain", "--untracked-files=no"], path):
        raise RuntimeError(f"{path} has modified tracked upstream files")


def gmp_environment():
    env = os.environ.copy()
    if subprocess.run(["pkg-config", "--exists", "gmp"], env=env).returncode == 0:
        return env, {"version": capture(["pkg-config", "--modversion", "gmp"], env=env)}, []
    # On Debian/Ubuntu, use the distro's development archive without root or an install.
    system = DEPS / "system"
    system.mkdir(exist_ok=True)
    packages = sorted(system.glob("libgmp-dev_*.deb"))
    if not packages:
        subprocess.run(["apt-get", "download", "libgmp-dev"], cwd=system, check=True)
        packages = sorted(system.glob("libgmp-dev_*.deb"))
    if len(packages) != 1:
        raise RuntimeError("expected a single local libgmp-dev archive in .deps/system")
    package = packages[0]
    prefix = system / "gmp"
    subprocess.run(["dpkg-deb", "-x", str(package), str(prefix)], check=True)
    pkgconfig, = prefix.glob("usr/lib/*/pkgconfig/gmp.pc")
    lib = pkgconfig.parent.parent
    multiarch = lib.name
    env["PKG_CONFIG_SYSROOT_DIR"] = str(prefix)
    env["PKG_CONFIG_PATH"] = str(pkgconfig.parent)
    includes = [str(prefix / "usr/include" / multiarch), str(prefix / "usr/include")]
    options = [f"-DCMAKE_LIBRARY_PATH={lib}"]
    for language in ("C", "CXX"):
        flags = " ".join(f"-isystem {path}" if " " not in path else f'-isystem "{path}"'
                         for path in includes)
        options.append(f"-DCMAKE_{language}_FLAGS={flags}")
    return env, {"version": capture(["pkg-config", "--modversion", "gmp"], env=env),
                 "package": package.name, "package_sha256": sha256(package)}, options


def build(jobs, cms_dynamic=False):
    lock = json.loads(LOCK.read_text())
    SOURCES.mkdir(parents=True, exist_ok=True)
    log_dir = DEPS / "logs"
    log_dir.mkdir(exist_ok=True)
    commands = []

    def run(label, argv, cwd=ROOT, env=None):
        log = log_dir / f"{label}.log"
        print(f"{label} · {log.relative_to(ROOT)}", flush=True)
        commands.append({"argv": argv, "cwd": str(cwd), "log": str(log.relative_to(ROOT))})
        with log.open("w") as output:
            proc = subprocess.run(argv, cwd=cwd, env=env, stdout=output, stderr=subprocess.STDOUT)
        if proc.returncode != 0:
            raise RuntimeError(f"{label} failed ({proc.returncode}). See {log}")

    def configure_make(label, argv, cwd, makefile):
        # Upstream configure rewrites the Makefile even when the configuration is identical.
        previous = (makefile.stat(), makefile.read_bytes()) if makefile.is_file() else None
        run(label, argv, cwd)
        if previous and makefile.read_bytes() == previous[1]:
            os.utime(makefile, ns=(previous[0].st_atime_ns, previous[0].st_mtime_ns))

    for name, pin in lock.items():
        path = SOURCES / name
        if not (path / ".git").exists():
            path.mkdir(exist_ok=True)
            run(f"init-{name}", ["git", "init", "--quiet"], path)
        if subprocess.run(["git", "cat-file", "-e", f"{pin['commit']}^{{commit}}"], cwd=path,
                          stderr=subprocess.DEVNULL).returncode != 0:
            run(f"fetch-{name}", ["git", "fetch", "--depth=1", pin["url"], pin["commit"]], path)
        if subprocess.run(["git", "rev-parse", "--verify", "HEAD"], cwd=path,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode != 0:
            run(f"checkout-{name}", ["git", "checkout", "--detach", pin["commit"]], path)
        verify_source(path, pin["commit"])

    parallel = f"-j{jobs}"
    cadical = SOURCES / "cadical"
    configure_make("configure-cadical", ["./configure", "--release"], cadical, cadical / "build/makefile")
    run("build-cadical", ["make", "-C", "build", parallel, "cadical"], cadical)
    sanitizer = cadical / "build-sanitize"
    sanitizer.mkdir(exist_ok=True)
    configure_make("configure-cadical-sanitize",
                   ["../configure", "--debug", "-fsanitize=address,undefined", "-fno-omit-frame-pointer", "-O1"],
                   sanitizer, sanitizer / "makefile")
    run("build-cadical-sanitize", ["make", parallel, "libcadical.a"], sanitizer)
    kissat = SOURCES / "kissat"
    configure_make("configure-kissat", ["./configure"], kissat, kissat / "build/makefile")
    run("build-kissat", ["make", "-C", "build", parallel, "kissat"], kissat)

    env, gmp, extra = gmp_environment()
    cms = SOURCES / "cryptominisat"
    run("configure-cryptominisat", [
        "cmake", "-S", ".", "-B", "build", "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release",
        "-DBUILD_SHARED_LIBS=OFF", f"-DSTATIC_BINARY={'OFF' if cms_dynamic else 'ON'}",
        "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON",
        f"-DFETCHCONTENT_SOURCE_DIR_CADICAL={SOURCES / 'cms-cadical'}",
        f"-DFETCHCONTENT_SOURCE_DIR_CADIBACK={SOURCES / 'cadiback'}", *extra,
    ], cms, env)
    run("build-cryptominisat", ["cmake", "--build", "build", "--parallel", str(jobs),
                               "--target", "cryptominisat5"], cms, env)
    # The upstream C99 recipe hides the POSIX getc_unlocked prototype on GCC 15.
    run("build-drat-trim", ["gcc", "-D_POSIX_C_SOURCE=200809L", "-std=c99", "-O2",
                          "drat-trim.c", "-o", "drat-trim"], SOURCES / "drat-trim")
    run("build-cake-xlrup", ["make", "cake_xlrup"], SOURCES / "frat-xor/cake_xlrup")

    run("build-abc", ["make", parallel, "ABC_USE_NO_READLINE=1", "ABC_USE_STDINT_H=1"], SOURCES / "abc")
    run("version-abc", [str(SOURCES / "abc/abc"), "-c", "version"], SOURCES / "abc")

    artifacts = {}
    for name, (dependency, relative) in ARTIFACTS.items():
        path = SOURCES / dependency / relative
        artifacts[name] = {"path": str(path.relative_to(ROOT)), "sha256": sha256(path),
                           "commit": lock[dependency]["commit"]}
    for name in ("cadical", "kissat", "cryptominisat"):
        executable = ROOT / artifacts[name]["path"]
        run(f"help-{name}", [str(executable), "--help"])
        run(f"version-{name}", [str(executable), "--version"])
    record = {"lock_sha256": sha256(LOCK), "pins": lock, "artifacts": artifacts,
              "commands": commands, "gmp": gmp,
              "compiler": {tool: capture([tool, "--version"]).splitlines()[0]
                           for tool in ("gcc", "g++", "cmake", "ninja")},
              "flags": {key: os.environ[key] for key in ("CC", "CXX", "CFLAGS", "CXXFLAGS", "LDFLAGS")
                        if key in os.environ}}
    temporary = DEPS / "build.json.tmp"
    temporary.write_text(json.dumps(record, indent=2) + "\n")
    temporary.replace(DEPS / "build.json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, default=min(4, len(os.sched_getaffinity(0))))
    parser.add_argument("--cms-dynamic", action="store_true",
                        help="link CryptoMiniSat's executable to the shared system libraries")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    try:
        build(args.jobs, cms_dynamic=args.cms_dynamic)
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
