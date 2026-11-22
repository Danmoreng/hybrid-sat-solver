# M3–M5 results

The frozen solver and primary runs use commit `2246878e071fa6e94ebef3e6812af9151dc472f7`. The paired proof-cost runner was added in `e508c2b` and checked the same candidate binary hash before running. Measurements used logical CPU 3 on the Intel Core i7-8750H with GCC 15.2. The SMT sibling remained under the host scheduler. The configuration, raw proofs and logs are stored under the local `results/m35-*` directories. Reproduction commands for the two primary runs are in the [README](../README.md).

## Implementation and trust boundary

- **M3.** The parser accepts native signed XOR input. Normalization cancels repeated variables and moves signs into the parity bit. The CNF detector indexes up to 100,000 original clauses and requires complete parity patterns of width at most eight. Connected gate chains become shared-variable components. The packed reducer computes rank, contradictions, units and signed equivalences, and carries original row IDs through each combination.
- **M4.** The CaDiCaL adapter observes the participating variables and uses a stack trail with chronological backtracking disabled in all candidate comparison profiles. The reference mode rebuilds the projected rows from current assignments. The incremental mode toggles projected bits and right-hand sides on assignment and undo. Both reduce only dirty components and keep the original equations available for explanations. The unchanged complete constraints loaded into CaDiCaL cover every combination of limits and disabled components. Matrices are limited to 256 rows and 256 columns. Root and search each have a separate eight-million row-by-column work limit. [Pinned CaDiCaL interface](https://github.com/arminbiere/cadical/blob/6b3d70b9ce00ecbce3f829bab76d185f0e92618c/src/cadical.hpp)
- **M5.** The proof tracer combines CaDiCaL's ordered LRUP hints with XLRUP extraction and explanation steps. CNF extraction names the original clause IDs. Each added algebraic clause names the XOR origins that entail it. The Python input adapter checks the byte-level SHA-256 and ordered assumption list, rebuilds the source view, and invokes the pinned CakeML checker. For native input the adapter reconstructs the deterministic linear-size gate encoding and the original normalized XOR rows. The adapter and the checker form the trust boundary. The certificate route covers one-shot scoped queries, with assumptions represented by unit clauses. SAT continues to use the independent original-input model checker. [Pinned XLRUP specification](https://github.com/meelgroup/frat-xor/blob/18cd6bc17af10a9891c10a846ce966166f9fe0dc/format.md)

Release and ASan/UBSan each passed all four CTest targets. The new checks include 300 exhaustive GF(2) systems, recovery across gate chains, independent explanation checks, and 1,200 scoped incremental queries per build with 1,140 backtracks in the incremental mode. The integration checks verify a nontrivial extracted CNF contradiction and a mixed CNF contradiction with search-time explanations. Mutations covered sign flips, a deleted essential proof step, altered input bytes or digest, and changed assumptions. The oversized-component regression checks both SAT and certified UNSAT through the full backend fallback.

## Paired solver comparisons

The CNF comparison used nine inputs and five repetitions per profile. The native comparison used seven inputs and four repetitions per profile. Solver wall time includes proof generation, and verification uses a separate limit and timer. PAR-2 below is the median of full-suite sums with a two-second solver limit. The 427 trials yielded 390 independently verified answers and 37 timeouts, with zero crashes, wrong answers or rejected certificates. The comparative runs used 104.476 solver CPU-seconds. Their combined solver bound was 854 core-seconds.

| CNF profile | Verified | Median PAR-2 (s) |
| --- | ---: | ---: |
| XOR off | 35/45 | 8.3502 |
| Extraction only | 35/45 | 8.3512 |
| Root | 40/45 | 4.3218 |
| Search with projection rebuild | 45/45 | 1.1649 |
| Search with incremental projection | 45/45 | 1.1623 |
| Kissat | 45/45 | 2.1027 |
| CryptoMiniSat parity | 45/45 | 0.3348 |

| Case | XOR off | Root | Trail | CryptoMiniSat parity |
| --- | ---: | ---: | ---: | ---: |
| `affine72-unsat` | 5 timeouts | 6.01 ms | 5.96 ms | 31.90 ms |
| `guarded48-unsat` | 200.64 ms | 200.31 ms | 15.87 ms | 30.26 ms |
| `guarded72-unsat` | 5 timeouts | 5 timeouts | 1,024.12 ms | 34.49 ms |

Root certified all five repetitions on `affine72-unsat` by combining 72 extracted rows of rank 71. For `guarded48-unsat` each trail run supplied 138 reasons and 42 conflict clauses. On the larger guarded CNF the trail profile exhausted its search work limit after adding valid explanations, then completed through the underlying CNF. Per-family mixed PAR-2 dropped from 4.2129 s with XOR off to 1.0531 s with trail. CryptoMiniSat's parity profile reached 0.1237 s on the same mixed CNFs. Both general controls stayed within 1% of the candidate with XOR off.

The separate native trail lane verified 28/28 trials at 0.0424 s median PAR-2. Native XOR off verified 20/28 at 8.1282 s, native root verified 24/28 at 4.0886 s, and native CryptoMiniSat verified 28/28 at 0.1704 s. On native `guarded72-unsat`, median solver and checker times were 6.61 ms and 64.46 ms for the candidate, and 33.89 ms and 2.26 ms for CryptoMiniSat. Application latency therefore depends on whether verification is in the synchronous path.

## Proof-production cost

Four matched repetitions compared the same profile with and without proof output. The median paired difference includes input hashing, antecedent bookkeeping and output. All proof-enabled probes passed the checker. The probes with proof output disabled are marked unverified in that dataset.

| Case | No proof (ms) | Proof enabled (ms) | Median paired overhead (ms) | Checker (ms) | Proof bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| `affine72-unsat`, root | 4.283 | 5.894 | 1.590 | 66.079 | 2,826 |
| `guarded72-unsat`, trail | 783.433 | 1,020.068 | 236.396 | 646.571 | 10,003,080 |

```sh
python3 tools/bench/proof_cost.py --reference results/m35-cnf --output results/m35-proof-cost --cpu 3
```

## GF(2) kernel comparison

The packed reducer and M4RI agreed on rank and consistency for all four measured matrices. Each number is the median of five batches of at least 210 ms per method. Both use fresh working storage and each batch includes the copy. The packed reducer also carries source-row provenance. M4RI was faster at the largest dense size.

| Rows × columns | Generated density | Packed (µs) | M4RI (µs) |
| --- | ---: | ---: | ---: |
| 32 × 64 | 6% | 1.341 | 5.480 |
| 64 × 96 | 18% | 13.516 | 28.104 |
| 128 × 128 | 50% | 83.596 | 86.489 |
| 256 × 256 | 50% | 349.866 | 264.514 |

M4RI 20240729-2build1 was downloaded and extracted locally. The local kernel run manifest records both Debian archive hashes and the exact command. The kernel's 12-second cap and the proof probe's 32-core-second bound bring the total preflight bound to 898 core-seconds. [M4RI project](https://github.com/malb/m4ri)

```sh
mkdir -p .deps/m4ri build/xor-check
(
    cd .deps/m4ri
    apt-get download libm4ri-dev=20240729-2build1 libm4ri-0.0.20200125=20240729-2build1
    for pkg in *.deb; do dpkg-deb -x "$pkg" root; done
)
g++ -std=c++20 -O3 -DNDEBUG -Isrc -isystem .deps/m4ri/root/usr/include \
    -Wall -Wextra -Wpedantic tools/bench/gf2.cpp src/algebra/xor.cpp \
    .deps/m4ri/root/usr/lib/x86_64-linux-gnu/libm4ri.a -o build/xor-check/gf2-compare
timeout 12s taskset -c 3 build/xor-check/gf2-compare
```

## Decision

Keep root and trail available for structured instances and leave the general default at XOR off. Both target profiles passed the predeclared gate against the feature-disabled candidate. The CNF comparison gives rebuild and incremental projection almost identical aggregate performance. The larger mixed CNF motivates a separate experiment on the cost and size of the certified proof path.
