# Boolean ANF ZDD results

The experiment compared equivalent Python representations on CPU 3, with four repetitions, five workloads and a 120 solver core-second ceiling. It bounded each trial at two seconds and 384 MiB, with a 100,000-node ZDD arena, two 32,768-entry operation caches and a 240,000-term explicit store. Independent coefficient counts agreed for every output row of all 56 completed runs. Four grouped-order runs exhausted the node cap.

| Workload | Explicit kernel (ms) | Interleaved ZDD (ms) | Grouped ZDD (ms) | Explicit terms | Interleaved nodes |
| --- | ---: | ---: | ---: | ---: | ---: |
| 8 disjoint binomials | 0.131 | 0.254 | 2.326 | 908 | 96 |
| 12 disjoint binomials | 2.524 | 0.472 | 37.621 | 14,356 | 192 |
| 16 disjoint binomials | 45.203 | 0.763 | 4 exhausted | 229,404 | 320 |
| Sparse quadratic, 12 variables | 0.844 | 4.885 | 4.823 | 3,709 | 2,176 |
| Sparse quadratic, 24 variables | 0.805 | 6.584 | 6.528 | 4,098 | 3,220 |

The 16-binomial kernel was about 59 times faster with the favorable ZDD order. Median peak process RSS fell from approximately 38.7 to 29.8 MiB. Materializing every row for exact comparison took 249 ms with the ZDD and 75 ms with the explicit terms. The sparse controls favored explicit terms by a factor of approximately six to eight in the kernel. This experiment measures representation and variable ordering. A certified SAT pipeline would also need to carry derivations efficiently in the compressed representation. The solver keeps its existing polynomial store.

The sparse workload uses the M7 quadratic generator and a bounded sequence of single-variable products and additions. The factorized workload uses the same rows and operations under both variable orders. The measured tree was `36259e3657182bfb09d84db057e4b563616e58e1`.

```sh
python3 tools/bench/anf_zdd.py --cpu 3 --repetitions 4 \
  --core-seconds 120 --output results/anf-zdd
```
