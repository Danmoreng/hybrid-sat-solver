# Normalized exact component-model cache

The opt-in `--decompose=cached-normalized` keeps the same local variable identities and per-query scope as the original cache. It sorts clauses and literals, deduplicates repeated clauses and literals, removes tautological clauses, and uses canonical signed XOR parity with repeated variables canceled. Compact CNF and native XOR rows are encoded separately. Lookup uses full string equality after hashing. Every normalized cache hit is checked against the scoped component before lifting. Payload telemetry counts admitted key bytes and signed model entries.

All 200 trials verified independently. Five rotated repeats ran on logical CPU 5 with identical 2 s solver limits for each arm. The old exact-key route and its profile remain available. The normalized route met the 20% targeted checked-time threshold on the two fresh reordered-CNF fixtures and the equivalent-signed-XOR fixture. Already identical and distinct controls stayed within 5% of the old cache on checked time. The evidence supports using the opt-in on workloads with reordered duplicates. [Trial CSV](trials.csv) · [Design](design.json) · [Summary](summary.json) · [Executable lock](freeze.json)

| Input | Old → normalized checked median | Old → normalized hits |
| --- | ---: | ---: |
| Historical reordered mixed | 51.5 → 43.4 ms | 0 → 179 |
| Fresh reordered CNF A | 75.1 → 58.3 ms | 0 → 383 |
| Fresh reordered CNF B | 86.9 → 65.5 ms | 0 → 479 |
| Fresh signed native equivalents | 64.2 → 50.9 ms | 0 → 239 |
| Distinct control | 51.9 → 52.5 ms | 0 → 0 |

On fresh CNF B, admitted payload fell from 200,160 to 413 bytes. The tests distinguish opposite native parity, redundant literals, and different user scopes. A scoped UNSAT proof was accepted only for its original user assumptions. Release and host ASan/UBSan/LeakSanitizer passed all 14 test targets.

```sh
design=benchmarks/search-reduction-pilot/cache-normalization/design.json
python3 tools/bench/cache_normalization.py "$design" /tmp/cache-normalization-inputs
for suite in component-cache component-cache-native; do
  python3 tools/bench/run.py --suite "$suite" --config component-cache-normalized \
    --manifest "/tmp/cache-normalization-inputs/$suite.json" --cpu 5 --repetitions 5 \
    --timeout 2 --checker-timeout 60 --file-mib 128 --core-seconds 500 \
    --order-seed 531627 --output "/tmp/cache-normalization-$suite"
done
```
