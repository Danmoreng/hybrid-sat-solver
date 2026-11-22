# Bounded parity-aware CDCL decisions

Test early choices that are expected to expose a propagation in an active XOR row. Use only variables already observed by the maintained parity propagator. Score variables in rows with two or three unassigned columns, with priority for a single decision that reduces a row to a unit. Bound the row selection, scored callbacks and suggested decisions. Let CDCL choose whenever the current rows do not identify a candidate.

Both profiles use the same maintained XOR reasoning and binary proof path. Compare guarded parity cases, a newly seeded mixed case, pure affine cases and ordinary CNF controls. Independently check every status and proof. Use the previous guarded parity search as the motivation and report work counters in addition to timings. Require at least 10% savings in verified time or additional certified solves before adopting the rule in a broader profile.
