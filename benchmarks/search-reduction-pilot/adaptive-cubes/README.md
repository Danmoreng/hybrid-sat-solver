# Adaptive conditional search

The opt-in `--decompose=adaptive-cubes` looks for a split whose two sides propagate new literals or whose one side closes by propagation. Each serious branch can dispatch small independent residuals to the existing Horn, 2-SAT or bounded circuit evaluator. Otherwise it uses a limited query in one persistent session with temporary assumptions. There are at most 31 visited nodes, four split levels and 600,000 units for propagation and split scoring. The shared backend allowance covers exploration and replay, with a reserve for the complete fallback. The external wall and file limits cover the entire process.

The independent branch verifier checks the actual, possibly unbalanced search tree. Each leaf is replayed against the source restricted by its actual path and the user's assumptions. Derived propagation information guides search within a leaf, and the replay derives the result from the source rather than trusting precomputed units. A partial tree cannot certify UNSAT.

All 84 trials verified across four arms with a 1 MiB output-file limit. The nested UNSAT benchmark closed three leaves at two split nodes and took 137.8 ms checked versus 169.5 ms using the existing cold cubes. The 24-vertex UNSAT case took 78.2 versus 177.1 ms and the 42-vertex late-SAT control took 32.6 versus 62.7 ms when adaptive search selected complete CDCL without splitting. The pigeonhole control stayed at 105.5 ms. SAT results on the small nested cases were similar. This pilot supports keeping the explicit strategy and its early fallback. It does not establish a generally better adaptive cutoff. [Design](design.json) · [Run freeze](freeze.json) · [Trials](trials.csv) · [Coverage and time](summary.json)

Release and host ASan/UBSan/LeakSanitizer passed all 14 targets. The tests check SAT on distinct paths, a real UNSAT split tree, and rejection after dropping proof bytes.

```sh
python3 tools/bench/abstraction_session.py \
  benchmarks/search-reduction-pilot/adaptive-cubes/design.json /tmp/adaptive-cubes-pilot \
  --candidate build/release/hybrid-sat --prior /path/to/aa47271-release
```
