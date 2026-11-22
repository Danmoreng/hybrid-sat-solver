# M8 cardinality encoding results

The signed cardinality source supports sequential prefix counters, balanced unary totalizers, bitonic comparator networks, ordered ITE BDDs and balanced binary full adders. Counts preserve repetitions and signs. Binary sums reserve enough bits for the maximum count. The independent source checker uses integer arithmetic for models and a separate ITE-count equivalence miter for UNSAT certificates.

Release and ASan/UBSan passed seven CTest targets, including 5,360 exhaustive count-to-circuit comparisons, signed 64-bit boundaries, malformed input, five proof bridges and a rejected change to the query. The measured source tree was `d70e6b1ed6e247053fef70c74435ccd12658c3ed`. Eight cases and four repetitions per profile used CPU 3 with a two-second solver limit and a 384-core-second bound.

| Encoding | Verified | Median suite PAR-2 |
| --- | ---: | ---: |
| Sequential | 32/32 | 45.12 ms |
| Totalizer | 32/32 | 44.53 ms |
| Sorting network | 32/32 | 53.80 ms |
| BDD | 32/32 | 46.74 ms |
| Binary adders | 32/32 | 47.77 ms |

On seven pigeons and six holes, totalizer reduced the median from 7.985 ms to 6.712 ms with the same 430 clause count. The BDD used 370 clauses and took 9.538 ms. Binary adders produced the smallest CNF on the signed repeated-literal quota case with 233 clauses. Bitwuzla 0.10.0 used exact unsigned bit-vector counts and produced 12 verified SAT models and 20 agreeing, uncertified UNSAT answers. The external lane includes SMT-LIB translation. [Bitwuzla release](https://github.com/bitwuzla/bitwuzla/releases/tag/0.10.0)

The totalizer is available for pigeonhole-like cases and sequential stays the default for cardinality input. The full suite did not reach the general promotion threshold. Exact commands, CNF sizes, bridge proofs and separate verifier timings are in the local `results/m8-cardinality` directory.
