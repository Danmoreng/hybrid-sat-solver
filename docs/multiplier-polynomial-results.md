# Bounded polynomial multiplier verification

Each method independently verified 21 of 24 runs on the eight fixtures. The comparison used CPU 3, three repetitions, a two-second solver limit and 96 solver core-seconds. The SAT pipeline used the existing hash circuit profile, miter, DRAT and original-source bridge. Its fixed reference circuit was generated with an alternate adder architecture and checked against integer multiplication before timing. The polynomial pipeline produced a source-bound verdict and used a separate packed exhaustive checker. Times include program startup.

| Case | Polynomial solve (ms) | Polynomial with check (ms) | SAT solve (ms) | SAT with check (ms) |
| --- | ---: | ---: | ---: | ---: |
| Ripple 3 equivalent | 63.15 | 125.33 | 5.80 | 219.91 |
| Carry-save 4 equivalent | 63.60 | 126.24 | 10.43 | 247.89 |
| Ripple 5 equivalent | 64.12 | 128.12 | 42.49 | 330.30 |
| Carry-save 6 equivalent | 64.89 | 136.26 | 250.94 | 703.70 |
| Ripple 7 equivalent | 67.35 | 173.68 | 1,043.01 | 2,174.68 |
| Carry-save 8 equivalent | 67.21 | 322.47 | 3 timeouts | — |
| Ripple 5 flipped output | 3 exhausted | — | 6.32 | 70.72 |
| Carry-save 8 rare fault | 67.09 | 130.57 | 8.67 | 75.48 |

The algebraic route cleared the combined-time target on all five equivalent cases shared by the methods. On the eight-bit equivalent circuit it used 4,259 term contributions and 148 live terms. The isolated eight-bit fault was verified only at operands 255 and 255. The flipped output left an expansion that exceeded the 32,768-term limit, so the polynomial tool returned UNKNOWN. The two negative controls favor SAT. No candidate verdict or SAT witness was rejected.

The result applies to explicitly unsigned full-width multipliers with up to eight bits per operand. The 188-byte eight-bit verdict is independently validated by exhaustive evaluation, so checker size and time still depend on input width. The reduction measures cancellation on these two circuit architectures. Industrial-scale proof production, SAT-validated local replacement and formally checked polynomial certificates are separate investigations. The standalone tool has no effect on the SAT solver's standard entry points.

The measured source tree was `e0092952528fefc379e9023a0fcafc9cd0c79fd2`. Unit coverage also compared 64 deterministic small AIGs to scalar exhaustive evaluation and exercised invalid certificates and both reduction limits.

```sh
cmake --build --preset release
python3 tools/bench/multiplier_run.py --cpu 3 --repetitions 3 \
  --core-seconds 96 --output results/multiplier-polynomial-final
```
