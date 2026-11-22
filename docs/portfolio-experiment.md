# Equal-core solver portfolio experiment

Race two independent solver processes on separate physical cores. Compare a heterogeneous structured-candidate and Kissat pair with two seeded CaDiCaL processes and two seeded Kissat processes. Run each seed-zero solver individually as a one-core reference. Use identical input bytes and limit every process consistently.

Measure elapsed time to the first answer, total solver CPU work until cleanup, individual peak RSS and an upper bound on combined peak RSS. Stop the remaining process group once an answer is observed and record its cancellation. Accept a result after independent original-model or certificate verification. Charge checker time separately.

Use fixed development fixtures that include planted SAT, guarded and unguarded parity, an arithmetic transition and ordinary UNSAT. Seek either an additional certified solve or a lower verified sum at the same two-core allocation. Keep one-core results in a separate comparison.
