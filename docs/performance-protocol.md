# Post-M12 performance protocol

The [performance plan](../SAT_SOLVER_PERFORMANCE_PLAN.md) is executed in milestone order. The frozen release uses the exact executable from the `2b88ce6` comparison, SHA-256 `040dd6ca66f4eaeea014376a88ca131628089afa7d0376cfd185ccfb3298a537`. The recorded build predates the two documentation-only commits. The reference job uses its published adaptive options, the same 30 CNFs and the pinned original-byte checkers.

## Frozen reference and first target

The [reference schedule](../benchmarks/performance/baseline.json) checks all 30 CNF hashes, records the expected status where present, and defines the repetition count before measurement. Five profiles include full-witness CaDiCaL, Kissat, the frozen hybrid and both one-thread CryptoMiniSat configurations. Each run uses one fixed logical CPU, 30 seconds for solver wall time, 180 seconds for the independent checker, 8 GiB of memory and a 1 GiB file limit. Inputs with a subsecond historical hybrid median receive eleven repeats. The seeded interleaving includes each case, profile and repetition. Solver time includes proof production and is scored at twice the solver limit on any unverified outcome. The per-case PAR-2 medians are summed.

M13 locks [the exact AIGER pairs and query interfaces](../benchmarks/performance/m13-arithmetic.json) before changing the solver. Array and Wallace networks consume the same unsigned operands in the same input order. The left operand occupies the first half of the input positions, with least significant bit first in each operand and in the products. Each miter asks for any differing output bit. The integer oracle exhaustively checks multipliers and confirms the single-pair mutant has exactly one counterexample. The 16- and 32-bit prefix and ripple adders have a carry output and an independent sampled arithmetic preflight. Their solver verdicts still require independent proof checking. The matched run assigns three repetitions to the potentially slow multiplier equivalence cases and eleven to the millisecond controls.

The [reserved public inventory](../benchmarks/performance/public-reserved.json) fixes 24 distinct, previously unused competition IDs from 24 named families by filename and size. Its archive and decoded input hashes will be recorded when the final solver configuration is frozen and the instances are first opened. The 300-second ceiling is 36,000 solver core-seconds for five profiles plus 7,200 for the additional documented CryptoMiniSat configuration. Checker time is budgeted separately.

## Completed measurements

- [Frozen baseline](performance/baseline-results.md)
- [M13 · Arithmetic proofs](performance/m13-arithmetic.md)
- [M14 · Startup](performance/m14-startup.md), [input](performance/m14-input.md) and [batch CLI](performance/m14-batch.md)
- [M15 · Bounded 4-CNF search and phases](performance/m15-four.md)
- [M16 · Checked sharing of complete AND definitions](performance/m16-sharing.md)
- [M17 · Mixed CNF circuit recovery](performance/m17-mixed.md)
- [M18 · Certified covered-input cubes](performance/m18-cubes.md)
- [M19 · Direct parity graph proofs](performance/m19-parity-graph.md)
- M20 · [Specialist scheduling pilot](performance/m20-pilot.md), [structured release validation](performance/m20-release-validation.md) and [public confirmation](performance/m20-confirmation.md)

## Reproduction

Preserve the reference binary before rebuilding and use a fresh results directory. The runner verifies its executable hash.

```sh
mkdir -p build/performance/base
cp -p build/release/hybrid-sat build/release/candidate-build.json build/performance/base/
python3 tools/bench/performance.py freeze-analogue \
  results/m12/analogue/instances.json results/m12/analogue/performance-baseline.json
cmp benchmarks/performance/baseline.json results/m12/analogue/performance-baseline.json
python3 tools/bench/performance.py run results/m12/analogue/performance-baseline.json \
  results/performance-baseline --baseline build/performance/base/hybrid-sat --cpu 4
python3 tools/bench/performance_arithmetic.py build/performance/m13-locked
cmp benchmarks/performance/m13-arithmetic.json build/performance/m13-locked/manifest.json
```

For the 30-case input materialization start from the [M12 reproduction guide](m12-reproduce.md). The underlying experiment runner retains the individual logs, complete witness and proof artifacts in the selected results directory. Each run writes its inputs, executable identities, dependency pins, limits and host environment alongside the raw trial records.
