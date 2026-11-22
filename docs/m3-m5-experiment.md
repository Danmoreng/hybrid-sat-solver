# M3–M5 XOR experiment

The hypothesis is that bounded root elimination saves search on affine contradictions and that trail propagation saves search on mixed CNF/parity problems. Detection, observation, proof generation and callback work may offset those gains. General CNFs are regression controls.

Run on frozen development seeds with the same CaDiCaL build and complete CNF encoding. Compare XOR off, extraction only, root elimination, projected-trail rebuild, and incremental projection with rollback. Include Kissat and the pinned CryptoMiniSat parity profile on identical CNF. In a separate native-input run, compare the candidate with CryptoMiniSat on the matching CNF-XOR bytes. No parameters are tuned on these seeds.

Use independent exhaustive assignment search and incremental differential traces. Check every SAT model against the original. Verify ordered algebraic and clausal proof steps with the pinned XLRUP checker using an independently rebuilt input view. Include extraction and inference in the certified UNSAT test. Keep all input constraints in the backend if any algebra limit is reached. Neither an unchecked answer nor a reference re-solve contributes a certified result.

Use one CPU and at most 900 solver core-seconds, preflighted across both runs. The checker has a separate limit. Promote a profile on its target family only if repeated validated PAR-2 improves by at least 10% or it solves additional instances. Keep the default off unless general controls also lose no solved instances and regress by at most 5%.
