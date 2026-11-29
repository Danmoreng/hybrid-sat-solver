# Published-default regression controls

The final solver implementation at `a696fa4` was paired with the published `8a07d89` executable. Neither arm enabled a new solver profile. Both used timing diagnostics and the same automatic binary proof selection. Twelve generated controls cover planted CNF, pigeonhole, plain and native affine systems, a ripple adder, a backdoor and a branch tree. Five rotated repetitions per arm yielded 120 independently verified answers, including 60 SAT models and 60 UNSAT proofs. Both arms verified every case.

The checked score across the 12 cases is the sum of the per-case medians. The published build scored 489.72 ms and the current build 487.60 ms. The largest per-case increase was 1.34%. The data cover a small regression screen. They provide no new SAT Competition or SHA speedup claim.

The pinned solver screen used five of the same plain-CNF problems and three native CNF-XOR problems. All 111 trials verified. The plain-CNF arms included the wrapper, CaDiCaL, Kissat and both CryptoMiniSat configurations. The native arms included three existing wrapper modes and native CryptoMiniSat. Results are independently checked under a 2-second solve limit, 60-second checker limit and 1 MiB maximum output file size.

[Default comparison design](design.json) · [Frozen cases](cases.json) · [Executable and resource lock](freeze.json) · [Default comparison trials](trials.csv) · [Pinned solvers and proof policies](comparators/freeze.json) · [Pinned solver trials](comparators/trials.csv)
