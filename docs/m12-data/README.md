# Frozen M12 data

`solver-trials.csv` has one row per scheduled end-to-end trial. `input-identities.csv` fixes the input and source identities per lane. `gf2-batches.csv` keeps the five fresh-state timings per matrix and engine. Times use seconds in the solver rows and microseconds in the kernel rows. Empty fields indicate measurements that were inapplicable or unavailable.

The local run directory contains complete process records, executable commands, input snapshots, results, proofs and checker outputs. Regenerate the portable tables from that directory with the following command.

```sh
python3 tools/export_m12.py --run-dir results/m12 --output docs/m12-data
```

The solver rows preserve every timeout and validation outcome. A checked SAT model or UNSAT proof has event `SOLVED`. Other events incur twice the configured solver timeout in PAR-2.
