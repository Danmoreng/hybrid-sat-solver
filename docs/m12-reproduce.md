# M12 frozen evaluation protocol

The candidate source is the M11 commit named in [the evaluation plan](../benchmarks/final_plan.json). All solver pins come from the dependency lockfile. The standard GCC release uses `-O3 -DNDEBUG`. The adaptive candidate uses the hybrid proof format. The feature-disabled candidate and CaDiCaL and Kissat controls use DRAT. The pinned CryptoMiniSat controls use XLRUP. Scoring includes proof production and records checker time separately. Each unchecked or unsolved trial contributes twice its solver timeout to PAR-2.

The 30-case [numbered analogue](../benchmarks/analogue30.json) is fixed before scoring. Identical CNF runs two repetitions at two seconds per case on one pinned CPU. The source lanes rerun 12 native XOR inputs against native CryptoMiniSat and 12 original circuit queries against the unoptimized candidate and the ABC pipeline. Kernel runs use matrices and seeds declared in `tools/bench/gf2.cpp`. The exact-reproduction manifest stays empty while original artifacts are unavailable.

The 12-case [SAT Competition sample](../benchmarks/sat2026.json) takes the midpoint of each of 12 equal-width intervals in the 400-entry published URI list. The compressed archives and exact decompressed CNFs have separate SHA-256 pins. Database IDs locate files. SAT Competition's main track uses its own hardware, 5,000-second cap and 32 GB limit. This sample uses a five-second cap, 8 GiB process memory limit and one run per case and profile. [Published URI list](https://satcompetition.github.io/2026/downloads/track_main_2026.uri) · [Official track conditions](https://satcompetition.github.io/2026/tracks.html)

Arithmetic source parameters use unsigned LSB-first operands. The product case constrains all ten output bits and both factors to be odd and greater than one. Multiplication graphs are compared with independent integer products over every assignment. SHA cases use one padded four-byte message block, the standard initial chaining value and one to four rounds. Their expected bits come from an integer reference checked against 59 standard 64-round SHA-256 computations, with generated AIGER outputs checked against that same reference on seven assignments per case. The per-case source record gives the free-bit mask, endian convention, constrained output bits and planted witness where applicable. [FIPS 180-4](https://csrc.nist.gov/pubs/fips/180-4/upd1/final)

## Run

On Linux x86-64 rebuild the pinned dependencies and release. A one-thread build host can choose any permitted CPU for measurement. Large official inputs require about 1.7 GiB for the two uncompressed snapshots, plus run logs and proofs.

```sh
python3 tools/build_deps.py --jobs 6
cmake --preset release
cmake --build --preset release
mkdir -p .deps/m4ri
(
  cd .deps/m4ri
  apt-get download libm4ri-dev=20240729-2build1 libm4ri-0.0.20200125=20240729-2build1
  for pkg in *.deb; do dpkg-deb -x "$pkg" root; done
)
python3 tools/bench/final_eval.py freeze --cpu 3 --output results/m12
python3 tools/bench/final_eval.py run --cpu 3 --output results/m12
```

The freeze records the actual compiler, candidate and baseline artifacts, runner files and input manifest hashes. The run rechecks those identities before measurement. The official download requires network access on a cold cache. The kernel accepts an extracted archive root via `--m4ri` when freezing. Use a fresh output directory for a reproduction. The raw JSONL, inputs, proofs, checker outputs and kernel CSV are stored under the run directory. `python3 tools/bench/report.py --run-dir results/m12/analogue` independently reconstructs the identical-CNF report from raw rows.

The reference execution recorded exit status 1 for the analogue lane because two CaDiCaL witnesses were rejected. All scheduled lanes finished and are exportable with `python3 tools/export_m12.py --run-dir results/m12 --output build/m12-export`. The [results report](m12-results.md) explains the separate full-witness diagnostic.
