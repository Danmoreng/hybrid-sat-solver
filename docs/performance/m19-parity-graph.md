# M19 · Direct parity contradictions from degree-two graphs

`--xor-graph=degree-two` inspects equations that the existing XOR path has already normalized or recovered from complete source clauses. It groups their incidence components and requires every variable in a selected component to occur twice. For a component with odd total right-hand side, all variables cancel and the row sum proves the empty clause. When several components qualify, the shortest supplies the certificate. The solver writes the original equation origins and one checked empty XOR consequence to the existing XLRUP format.

The four size points use fresh cycle-plus-matching graphs with 48, 104, 168 and 260 vertices. The controls have even total charge, two separate components with one odd component, and an odd total charge with a variable occurring three times. The latter has a planted SAT assignment. A control outside the rule continues through the usual Gaussian path.

The CNF and native XOR source encodings have independent matches. Each lane compares the frozen and current split-aware Gaussian path, the direct graph path and CryptoMiniSat with documented parity settings. They ran on CPU 4 and CPU 5 respectively, with eleven interleaved repetitions except for the 260-vertex graphs, which used three. Each solver got 30 seconds and each independent checker 180 seconds. The limits were 8 GiB memory and 1 GiB proof/log file size.

[CNF schedule](../../benchmarks/performance/m19-cnf.json) · [Native XOR schedule](../../benchmarks/performance/m19-native.json)

## Measurements

| Input | Frozen 48/104/168 cold solver (ms) | Graph 48/104/168 cold solver (ms) | Frozen 260 | Graph 260 solver / verified total (ms) | CryptoMiniSat 260 solver / verified total (ms) |
| --- | ---: | ---: | --- | ---: | ---: |
| CNF | 6.107 / 6.552 / 6.892 | 6.131 / 6.122 / 6.276 | 3 timeouts | 6.707 / 82.810 | 42.541 / 49.452 |
| Native | 6.385 / 6.553 / 6.897 | 5.898 / 5.917 / 6.059 | 3 timeouts | 6.272 / 82.488 | 42.031 / 45.636 |

Of the 552 trials, 540 verified and 12 reached the solver limit. The latter are the frozen and current Gaussian runs on the largest graph. Target PAR-2 fell from 60.020 s to 0.025 s on CNF and 0.024 s on native XOR. The size-260 internal solver phase, including equation extraction and certificate output, took 0.533 ms on CNF and 0.233 ms on native input. Its proofs were 5,507 and 3,230 bytes respectively. On the three Gaussian-solvable graphs, verification dominated both hybrid profiles and the checked gain stayed small. CryptoMiniSat remained faster when timing the complete verified path on these cases.

The even and third-occurrence cases returned verified SAT through the general path. A 38-row odd component gave the direct proof in the two-component control. The control PAR-2 sums stayed within the 5% bound. Include the graph proof in the M20 selection trial because it verifies an additional size and preserves coverage on the controls. Release and ASan/UBSan passed all 12 targets, including rejection of a missing terminal XOR step. [CNF trial rows](m19-cnf-trials.csv) · [Native trial rows](m19-native-trials.csv) · [CNF comparison](m19-cnf-comparisons.md) · [Native comparison](m19-native-comparisons.md)

```sh
python3 tools/bench/performance_parity_graph.py build/performance/m19-data
cmp benchmarks/performance/m19-cnf.json build/performance/m19-data/cnf/manifest.json
cmp benchmarks/performance/m19-native.json build/performance/m19-data/native/manifest.json
python3 tools/bench/performance.py run build/performance/m19-data/cnf/manifest.json \
  results/performance-m19-cnf --baseline build/performance/base/hybrid-sat --cpu 4
python3 tools/bench/performance.py run build/performance/m19-data/native/manifest.json \
  results/performance-m19-native --baseline build/performance/base/hybrid-sat --cpu 5
```
