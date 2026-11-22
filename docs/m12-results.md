# M12 frozen evaluation results

The standard release candidate came from commit `5cd343142175d006ecbba80829e7953f034aeb63`. Its binary SHA-256 was `0a856171d82eee26a97e0aa1e982567c9b29a5f87afb43d142df67449d21f395`. The locked baselines were CaDiCaL 3.1.0, Kissat 4.0.4, CryptoMiniSat 5.18.0 and ABC at `bd23a97`. All lanes ran on logical CPU 3 of an Intel Core i7-8750H with GCC 15.2.0. The SMT sibling was available to the host. Solver wall time includes proof production and checker time is recorded separately. Each unverified or unsolved response incurs twice its solver timeout in PAR-2.

The premeasurement source tree was `69a9a3603e24570900e212a33ef3b9eba3938fcc`. The [protocol](m12-reproduce.md), [input identities](m12-data/input-identities.csv), [solver trials](m12-data/solver-trials.csv) and [kernel batches](m12-data/gf2-batches.csv) make the figures below reproducible. The local `results/m12` tree also contains the exact executable arguments, per-lane reports, source inputs, original models and certificates, checker logs and build metadata.

## Identical CNF

Two repetitions per profile on the 30-case analogue, with a two-second solver cap.

| Configuration | Verified SAT | Verified UNSAT | Median suite PAR-2 |
| --- | ---: | ---: | ---: |
| Adaptive | 30 | 28 | 5.742 s |
| Hybrid SAT default | 30 | 28 | 5.935 s |
| CaDiCaL CLI | 28 | 28 | 9.488 s |
| Kissat | 30 | 28 | 5.526 s |
| CryptoMiniSat default | 30 | 28 | 6.409 s |
| CryptoMiniSat parity | 30 | 28 | 6.389 s |

Adaptive used 3.3% less PAR-2 than the feature-disabled candidate. Kissat had the best aggregate and led on pigeonhole and most small arithmetic cases. Adaptive solved the 62-vertex Tseitin contradiction in 5.97 ms versus 31.22 ms for parity CryptoMiniSat, 123.51 ms for Kissat and 462.18 ms for the feature-disabled candidate. The 52-vertex guarded contradiction took 16.57 ms adaptive versus 31.04 ms with parity CryptoMiniSat and 151.66 ms with Kissat. On pigeonhole-8, Kissat took 118.87 ms, feature-disabled Hybrid SAT 481.18 ms and adaptive 746.56 ms. CryptoMiniSat parity was faster than the original CNF candidate on the three-round SHA-256 case. All six configurations timed out on the four-round SHA-256 case.

CaDiCaL's default witness on the three-round SHA-256 case assigned 785 of 2,280 variables and the checker could not confirm that it satisfied the original formula. Both frozen trials carry the runner's `WRONG_ANSWER` event and the PAR-2 penalty. A separate diagnostic using `--modelalllits=1` produced a verified witness assigning all 2,280 variables. That confirms the SAT answer and leaves the frozen certificate outcomes intact. The diagnostic command and output are in local `results/m12/diagnostics/cadical-full-witness`.

### Official SAT Competition sample

The 12 selected inputs ran once per profile with a five-second cap. CaDiCaL and the default candidate solved the same SAT case in 4.744 s and 4.787 s, respectively, giving PAR-2 totals of 114.744 s and 114.787 s. The adaptive profile, Kissat and both CryptoMiniSat configurations each had 12 timeouts and PAR-2 of 120 s. This short-limit comparison produced only two verified answers across 72 trials and is insufficient for a broad ranking. [Sample manifest](../benchmarks/sat2026.json) · [Competition track conditions](https://satcompetition.github.io/2026/tracks.html)

## Native XOR and original circuits

| Native XOR configuration | Verified | Median suite PAR-2 |
| --- | ---: | ---: |
| Adaptive | 48/48 | 70.4 ms |
| Native encoding without parity | 48/48 | 640.6 ms |
| CryptoMiniSat native | 48/48 | 230.6 ms |

The adaptive profile was 3.28× faster than CryptoMiniSat by this native-suite score. Results include four repetitions on each input, with solver, proof and model work included. CryptoMiniSat won two individual small affine SAT cases.

| Circuit source profile | Verified | Median suite PAR-2 |
| --- | ---: | ---: |
| Off | 33/36 | 4.566 s |
| Hash | 33/36 | 4.427 s |
| Rewrite | 33/36 | 4.221 s |
| Sweep | 33/36 | 4.402 s |
| ABC then solve | 33/36 | 5.261 s |

On the duplicate-cone miter, rewrite removed all 24,807 live gates and cut the median source-to-proof time from 80.91 to 39.47 ms. The ABC pipeline took 106.38 ms. On the three-round SHA-256 source, rewrite cut the median from 424.10 to 119.98 ms. The four-round query accounted for all 15 circuit-source timeouts. The constrained product source used 5-bit operands and a full 10-bit output. Its witness was independently checked against the AIGER source, whose arithmetic had been exhaustively compared with integer multiplication.

## Fresh GF(2) kernel

Each sample starts from the same fresh matrix state. The packed kernel also tracks proof provenance. M4RI includes a matrix copy. Both engines agreed on rank and consistency for every timed operation.

| Matrix | Generation density | Packed median | M4RI median |
| --- | ---: | ---: | ---: |
| 44 × 72 | 12% | 2.982 μs | 7.945 μs |
| 76 × 112 | 27% | 24.973 μs | 33.522 μs |
| 144 × 144 | 49% | 109.006 μs | 71.830 μs |
| 244 × 248 | 66% | 319.646 μs | 184.076 μs |

The packed representation led on these smaller, sparser matrices. M4RI led on these larger, denser matrices.

## Reproduction scope

Across the four end-to-end lanes, 657 of 756 trials were independently verified, 97 reached the solver cap and the two partial baseline witnesses went unverified in the scheduled runs. The packed and M4RI kernel checks are separate.

All nine release CTest targets passed after evaluation. The frozen solver source also passed the ASan/UBSan suite at M11. Regenerating the analogue produced byte-identical CNF, native XOR and circuit manifests. Regenerating the portable CSV files from the full run reproduced all three files byte for byte.

The exact reproduction manifest still lacks the original instances, definitions and measurements. The numbered suites provide evidence on analogous families. The measured specialized gains support the opt-in adaptive profile for native XOR and clausal Tseitin or guarded parity, and the rewrite profile for redundant circuit sources. The general CNF default stays on the plain CDCL path. [Exact-reproduction manifest](../benchmarks/tweet_reproduction.template.json)
