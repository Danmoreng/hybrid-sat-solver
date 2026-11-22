# Checked four-cube results

The sequential cube profile verified all 24 runs. Flat solving and a single separator each verified 20 of 24. Their eight timeouts were on the same large two-switch contradiction. Four repetitions ran on CPU 3 with a two-second solver cap and a 144 solver core-second ceiling. The measured source tree was `13a613e21e85fc11854e9a8166f15b502749c274`.

| Case | Flat solve (ms) | Separator solve (ms) | Four-cube solve (ms) | Flat with check (ms) | Four-cube with check (ms) | Leaves tried |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Two switches, 42 vertices, early SAT | 6.47 | 8.24 | 6.38 | 60.59 | 61.03 | 1 |
| Two switches, 42 vertices, late SAT | 6.33 | 8.15 | 7.47 | 60.07 | 61.47 | 4 |
| Two switches, 42 vertices, UNSAT | 196.71 | 198.94 | 7.34 | 319.71 | 81.41 | 4 |
| Two switches, 70 vertices, UNSAT | 4 timeouts | 4 timeouts | 8.14 | — | 87.89 | 4 |
| One switch, UNSAT | 87.70 | 7.47 | 87.34 | 177.85 | 177.32 | 0 |
| Pigeonhole control | 75.32 | 75.41 | 75.39 | 154.58 | 154.63 | 0 |

On the smaller two-switch contradiction, the bundle fell from 1,300,804 to 3,553 bytes and verified time fell by 75%. The larger contradiction needed all four proofs and produced a 5,853-byte bundle. The one-switch comparison shows where the existing separator is the better choice. The four-cube profile kept the complete backend on controls with fewer than two eligible variables.

The candidate checks at most eight shortlist variables, scans no more than 300,000 lookahead units and limits each residual probe to 12,000 CDCL conflicts. The checker reconstructs the original scoped residual at each leaf. It rejects repeated split variables along a path and incomplete coverage. The one-core experiment exercises the benefits of partitioning before a separate parallel-portfolio comparison.

```sh
cmake --build --preset release
python3 tools/bench/generate.py
python3 tools/bench/run.py --suite cube-and-conquer --config cube-and-conquer --cpu 3 \
  --repetitions 4 --timeout 2 --core-seconds 144 --output results/cube-and-conquer
```
