# M11 DIMACS parsing and compiler experiment

The pre-change profile showed 169 ms parsing and 92 ms loading on a 360,000-clause early contradiction. The guarded parity case spent 14 ms in parity search and the pigeonhole case spent 80 ms in CDCL and proof closure. Use these development cases to target the largest measured phase and bound regressions on the search-heavy cases. Also include a planted SAT control.

Replace per-line token streams with a scalar tokenizer over borrowed byte spans. Preserve DIMACS row boundaries, CRLF, clause continuation, native rows, range checks and proof input hashes. Compare old and new release binaries using the same input bytes, limits and policy, with independent verification for every answer and proof. Report solver wall and parser phase as separate quantities. A 20% or greater median parser improvement on the large fixture, no new correctness failure, and a regression allowance of 10% or 2 ms, whichever is greater, gate the change.

Save representative before and after call profiles and run the comparison with default GCC release flags, LTO and PGO. Train PGO on M10 development inputs. Keep build variants separate from the source change and use the standard release for final evaluation unless a build variant reliably wins the controls.
