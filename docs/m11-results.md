# M11 parser performance

On the profiled 360,000-clause early contradiction, the pre-change solver spent 169 ms parsing and 92 ms loading. Guarded parity concentrated time in row reduction. The pigeonhole control concentrated time in CaDiCaL propagation and analysis. The parser now scans the existing line buffer directly, preserving the input grammar and byte-exact input digest.

The before source was commit `f4d18b5` and the measured after source tree was `5324cdeb023e4464a1c6cd272535903e12b2f49c`. Measurement used CPU 3, five fresh processes per case and variant, the adaptive profile and independent answer checking. All 80 outcomes were verified. Each case produced byte-identical solver output and proof across builds. The guarded case also retained its 137 propagations, 45 conflicts and 818 incremental rebuilds.

| Case | Before wall | After wall | Before parse | After parse |
| --- | ---: | ---: | ---: | ---: |
| 360,000 clauses | 250.988 ms | 183.722 ms | 156.998 ms | 89.406 ms |
| Guarded XOR UNSAT | 17.219 ms | 17.269 ms | 1.368 ms | 1.312 ms |
| Pigeonhole | 81.312 ms | 81.384 ms | 1.323 ms | 1.294 ms |
| Planted CNF | 9.568 ms | 9.508 ms | 1.626 ms | 1.454 ms |

On the large input the parser improved by 43.1% and the full solve by 26.8%. The five parser timings spanned 156.80–157.99 ms before and 89.26–89.99 ms after. Loading and proof activity account for nearly all the remaining time. The three controls met the predeclared gate. Release and ASan/UBSan passed all nine CTest targets.

LTO and PGO wall medians were 183.973 ms and 173.295 ms on the large case. The PGO gain on the two untrained search-heavy controls was 1.6–3.9%. One planted control also participated in training. The frozen evaluation uses the standard release build. Gprof used 10 ms samples and a non-instrumented CaDiCaL archive. Its function samples are coarse and the program phase timings provide the primary comparison.

## Reproduce

Build the dependencies and generate the development inputs first. Archive `f4d18b5` into a separate source directory and configure it using the same absolute `CADICAL_SOURCE_DIR` as the current release. Build `hybrid-sat` with GCC `-O3 -DNDEBUG` and `CMAKE_EXPORT_COMPILE_COMMANDS=ON`. For the old and new profiles, build separately with `-O3 -DNDEBUG -g -pg`. In a fresh working directory per fixture run the executable with `--policy=adaptive --proof solver.proof INPUT`, then use `gprof -b EXECUTABLE gmon.out`. Generate the large fixture with `python3 tools/bench/dimacs_run.py --prepare build/parse-heavy.cnf`.

For LTO configure a separate build of the current source with `-O3 -DNDEBUG -flto=auto`. For PGO use `-O3 -DNDEBUG -fprofile-generate=PROFILE_DIR` and run the candidate on `policy-guarded-sat`, `policy-affine-unsat`, `policy-sparse-mixed`, `policy-affine-parts-sat` and `policy-planted` using the adaptive profile and proof output. Reconfigure that same build directory with `-O3 -DNDEBUG -fprofile-use=PROFILE_DIR -fprofile-correction -Werror=missing-profile`.

```sh
python3 tools/bench/dimacs_run.py --before build/m11-dev/before-release/hybrid-sat \
  --lto build/m11-dev/lto/hybrid-sat --pgo build/m11-dev/pgo/hybrid-sat \
  --cpu 3 --output results/m11-parser
```

Local `results/m11-parser` contains every raw trial, frozen input, machine metadata and build hashes. Local `results/m11-hotpaths` contains the gprof profiles, phase logs, variant build logs and correctness results. The before and after profiled binary SHA-256 hashes were `51e321083e0b0610957ff80a34061e5eb39d73a32e3180a21f396ebeccace72e` and `5da2d3452d0511960ad6edbda1122b3794ae9c65614bd4b0263fec29007b3d87`.
