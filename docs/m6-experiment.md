# M6 ElimLin experiment

Test whether deriving short affine facts from square-free nonlinear equations reduces CDCL work beyond the same CNF encoding with GF(2) reasoning. Off and ElimLin use the same complete source constraints. Compare on native ANF with a pinned Bosphorus release and on a fixed set of small nonlinear and affine controls.

Use original Boolean evaluation for SAT and an independently checked semantic bridge for UNSAT. Replay row addition, substitutions and monomial-unit derivations independently before attributing results to ElimLin. Limit passes, stored terms, equation width, operations and elapsed time. Keep all original equations enforced on exhaustion. Preflight at most 900 solver core-seconds and keep checker time separate. Leave the feature opt-in if the target suite shows no repeatable validated gain of at least 10% or additional solved cases.

The first run exposed a concrete cost on the lifted contradictions. ElimLin proved a constant contradiction while the encoder still emitted the original gate definitions and unrelated facts. The follow-up will retain the provenance view and encode the proved constant directly. It uses new graph seeds and sizes. Compare lifted SAT and lifted UNSAT separately, alongside unchanged controls, with the same certified profile settings.
