# Exact Walsh projection results

All 60 trials matched the independent per-pattern counts, using five source tables, four repetitions and three implementations on CPU 3. Each subprocess ran 12 fresh operations per trial with a two-second cap and 256 MiB. The solver-core ceiling was 120 seconds. The measured source tree was `c2e3231e16d1d3fc7a362aaf5b6adf71dcdfeb01`.

| Truth table | Enumeration (µs) | Packed projection (µs) | Walsh projection (µs) |
| --- | ---: | ---: | ---: |
| Affine, 8 variables | 26.55 | 5.69 | 102.19 |
| Affine, 12 variables | 740.48 | 29.99 | 2,730.96 |
| Mixed, 12 variables | 721.96 | 30.09 | 2,715.43 |
| Mixed, 14 variables | 6,524.52 | 85.67 | 15,568.15 |
| Unstructured, 14 variables | 6,635.44 | 87.20 | 17,694.89 |

The spectral calculation uses the low-interface coefficients of a full integer Walsh transform and a restricted inverse transform. It gives exactly the same counts. For these packed truth-table inputs, forming the spectrum was consistently expensive. The packed path remains the implementation for local projection. This kernel comparison addresses exact small marginals from an existing packed truth table.

```sh
python3 tools/bench/walsh_projection.py --cpu 3 --repetitions 4 --core-seconds 120 \
  --output results/walsh-projection
```
