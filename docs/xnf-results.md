# Certified XNF reification and resolution results

All 128 runs verified, including all Xorcle UNSAT outputs with its independent LRUP parity checker. The comparison used seed zero, four repetitions on CPU 3, a two-second solver cap and 256 solver core-seconds. All candidate profiles used maintained XOR and binary XLRUP. The measured source tree was `43e264f30deb255c0827cd416704eccfc9f6fafa`.

| Selected case | Separate with check (ms) | Shared with check (ms) | Resolve with check (ms) | Xorcle with check (ms) |
| --- | ---: | ---: | ---: | ---: |
| Short parity chain, UNSAT | 76.26 | 73.27 | 70.50 | 5.78 |
| Long parity chain, UNSAT | 117.36 | 94.47 | 102.87 | 5.99 |
| Wide fanout, SAT | 204.36 | 90.72 | 91.19 | 79.53 |
| Wide fanout, UNSAT | 229.28 | 93.35 | 74.22 | 6.06 |
| Two-switch disjunctions, UNSAT | 105.84 | 106.15 | 120.96 | 11.27 |
| Planted wide disjunctions, SAT | 82.41 | 82.66 | 83.30 | 263.45 |
| Ordinary pigeonhole, UNSAT | 124.77 | 124.87 | 125.16 | 908.97 |

On wide fanout SAT, sharing reduced the encoding from 62,386 to 4,786 clauses and solver time from 93.79 to 14.02 ms. On wide fanout UNSAT, twelve checked resolution steps closed the transformed query with an empty clause. The long chain and two-switch cases reached the 128-step limit and the added constraints raised cost versus sharing. The resolution pass remains explicit. It tests up to 20,000 complementary pairs on eligible bounded inputs and adds at most 128 resolvents. All profiles preserve a complete Boolean encoding of the original source.

Xorcle is the stronger reference on the structured native UNSAT cases here. It solves directly on the parity disjunctions and its LRUP checker avoids the separate CNF bridge. The reified candidate is faster on the planted-wide and ordinary controls. The native reference is Xorcle 0.2.0 at `09cc1c0261d2d44157086294c342f7717f7737d0`. Its Release build used the upstream host-CPU optimization, and the LRUP checker was compiled with Rust 1.93.1. [Xorcle reference source](https://github.com/glenn-sun/xorcle/tree/09cc1c0261d2d44157086294c342f7717f7737d0)

Release and sanitizer tests include 36 exhaustive small source systems, signed duplicate variables, source assumptions, malformed inputs and an altered resolution trace.

```sh
git clone https://github.com/glenn-sun/xorcle.git .deps/src/xorcle
git -C .deps/src/xorcle checkout --detach 09cc1c0261d2d44157086294c342f7717f7737d0
cmake -S .deps/src/xorcle -B .deps/src/xorcle/build -DCMAKE_BUILD_TYPE=Release
cmake --build .deps/src/xorcle/build --target xorcle --parallel 4
rustc --edition 2021 -O -o .deps/src/xorcle/build/check_lrup_parity \
  .deps/src/xorcle/tools/check_lrup_parity.rs
cmake --build --preset release
python3 tools/bench/xnf_run.py --cpu 3 --repetitions 4 --core-seconds 256 --output results/xnf
```
