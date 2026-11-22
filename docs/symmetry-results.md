# Certified signed swap results

Both profiles verified 24 of 28 runs. All eight timeouts were on the 64-vertex symmetric contradiction. The schedule used four repetitions, CPU 3, a two-second solver cap and 112 solver core-seconds. The measured source tree was `7a7bc165f082c8edba617f93ecddd6f3841a6e82`.

| Case | Flat solve (ms) | Swap solve (ms) | Flat with check (ms) | Swap with check (ms) | Verified exchanges |
| --- | ---: | ---: | ---: | ---: | ---: |
| Symmetric 44, SAT | 6.00 | 6.82 | 58.34 | 59.13 | 1 |
| Symmetric 44, UNSAT | 52.13 | 82.18 | 131.53 | 173.12 | 1 |
| Symmetric 64, UNSAT | 4 timeouts | 4 timeouts | — | — | — |
| Signed 44, UNSAT | 52.29 | 139.25 | 131.84 | 249.57 | 1 |
| Broken twin, SAT | 5.98 | 6.65 | 58.29 | 59.01 | 0 |
| Pigeonhole control | 75.51 | 75.59 | 155.35 | 154.63 | 0 |
| Planted control | 6.35 | 7.11 | 59.12 | 59.77 | 0 |

The symmetry profile found the intended signed and unsigned exchanges, and rejected the broken twin. On the two equivalent 44-vertex UNSAT variants, the extra predicate changed search and grew the proofs from roughly 274 KB to 440 and 880 KB. The predeclared improvement gate was missed. The option stays experimental. The detector examines up to 16 candidates among 24 high-incidence variables, checks the full clause multiset including scoped units, and accepts at most eight disjoint exchanges on sources with up to 8,192 variables, 4,000 rows and 24,000 flat clause entries.

The independent checker verifies each claimed permutation, reconstructs the lexicographic clause for that pair, and checks the terminal proof. Unit coverage includes a signed exchange, an intentionally altered proof pair, a scope that invalidates the exchange, and original-model checking.

```sh
cmake --build --preset release
python3 tools/bench/generate.py
python3 tools/bench/run.py --suite symmetry --config symmetry --cpu 3 \
  --repetitions 4 --timeout 2 --core-seconds 112 --output results/symmetry
```
