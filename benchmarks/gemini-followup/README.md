# Gemini follow-up after M56

The frozen M56 source is `99ef45f8` and the published results are at `a4c6072`. The reference executable has SHA-256 `09e7b72d01abab4890ee9191971d5b63c601146624afd2479af84976f578240f`. For the original profiles and measured coverage, see the [M56 benchmark record](../frontier32/README.md).

## Shuffled CNF recovery

The selector preserves successful prefix matches and explicit recovery options. An eligible plain CNF can qualify after a prefix miss if it has at least 128 clauses, at least one unit, at least 16 binary clauses and at least 1% binary clauses. At least 90% of clauses must have width two through four, at most 5% may have width above four, and the presence of an empty clause disqualifies the formula. One in 64 unsigned triple or quadruple supports is selected by a fixed hash. Recovery requires at least eight complete parity supports and at least one complete parity support per eight sampled supports. A sample with more than 4,096 distinct supports is rejected. Complementary masks alone cannot trigger recovery.

All development trials ran on logical CPU 5. The frozen M56 prefix timed out on the three shuffled inputs under a 12-second diagnostic cap. The experimental prefix mode timed out on all three at eight seconds in each of three repeats. The table gives process wall time in seconds. Shape and sampled times are medians with the full three-trial range.

| Shuffled case | M56 forced | Shape-only median (range) | Sampled median (range) |
| --- | ---: | ---: | ---: |
| h12-middle-935802 | 0.090 | 0.088 (0.088–0.089) | 0.090 (0.089–0.092) |
| h22-early-935805 | 0.123 | 0.124 (0.123–0.125) | 0.126 (0.124–0.126) |
| h26-early-918401 | 0.916 | 0.916 (0.911–0.927) | 0.918 (0.910–0.923) |

Recovery covered all original clauses on the three opened cases and both variable renamings of each. Independent validation checked the original CNF and SHA-256 digest. The sampled scan took about 2 ms on the original shuffles and 3.4 ms on the six renamings. The shape-only selector attempted recovery on both random controls. The sampled selector avoided both attempts and rejected the pure parity control. It spent about 3.8 ms reconstructing the mixed parity control, where 9,602 of 13,502 clauses were covered. The backend returned a verified model for that case.

After freezing the thresholds, both fresh SHA families passed in original, shuffled and shuffled-renamed CNF form. The sampled selector triggered on each of the four shuffled representations. The replay covered 25/25 representations (M56 24/25) and 14/14 representations (M56 13/14), including the two UNSAT certificates, under the original per-suite 75-second and 300-second solver limits. Release and address/undefined-behavior sanitizer tests passed 12/12 each at this checkpoint.

The [selector trial export](selector.csv) includes the executable and input hashes, flags, validation status and separate solver and checker times. Regenerate the controls with [gemini_selector_cases.py](../../tools/bench/gemini_selector_cases.py) after preparing the existing [post-release](../post-release/README.md) and [frontier](../frontier32/README.md) inputs.
