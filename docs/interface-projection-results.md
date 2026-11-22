# Verified local projection results

Annotated projection and four cubes each verified all 20 runs. Flat solving verified 16 of 20 and timed out on the larger one-pattern contradiction. Each solver used CPU 3, four repetitions and a two-second cap. The schedule reserved 120 solver core-seconds. The measured source tree was `187dd4aa4b2838488af4d4f8090ea586efb18cf3`.

| Case | Flat with check (ms) | Four cubes with check (ms) | Projection with check (ms) | Allowed interface assignments |
| --- | ---: | ---: | ---: | ---: |
| Large contradiction | 4 timeouts | 88.51 | 82.55 | 1 |
| Late SAT | 60.60 | 61.60 | 63.52 | 1 |
| Two-pattern contradiction | 362.11 | 83.93 | 89.66 | 2 |
| All patterns, SAT | 90.82 | 60.55 | 63.52 | 4 |
| Empty projection | 73.88 | 84.18 | 68.85 | 0 |

Projection handled the known partition well and beat flat search on the two targeted nontrivial contradictions. Its checker only replayed one or two residual proofs on the first and third cases. Against four cubes, the Python prototype consumed more solver time whenever it invoked a residual solver, though checking fewer leaves gave it a modest total win on the largest case. The empty case required only the independently checked prefix truth table.

This pilot accepts an annotated prefix of up to 96 clauses with up to 14 local and four interface variables. It uses exact packed Boolean evaluation with an independent scalar checker. SAT models are verified on the original query. UNSAT uses all admitted interface assignments and the separately verified proof for each residual. The four-cube profile remains the general option without an annotated partition.

```sh
cmake --build --preset release
python3 tools/bench/interface_run.py --cpu 3 --repetitions 4 --core-seconds 120 \
  --output results/interface-projection
```
