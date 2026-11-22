# Hybrid SAT Solver Development Plan

An implementation and research roadmap for Codex

Prepared 22 November 2026

The next performance milestones, M13–M20, build on the measured release and define experiments, reference solvers and adoption criteria. [Performance improvement plan](SAT_SOLVER_PERFORMANCE_PLAN.md)

## 1 Project objective

Build a correct, measurable SAT solver that combines an established conflict driven clause learning engine with selected circuit and algebraic reasoning techniques. Optimize for substantial improvements on explicitly defined structured problem families, while measuring performance on broader SAT workloads.

The recommended first architecture is C++20 with CaDiCaL as the complete search engine, a structure preserving circuit front end, and an optional GF(2) reasoning module. Use Python for experiment orchestration, independent validators, generators, and reports. Keep Python outside the timed solver hot path.

Success means reproducible, independently checked improvements over strong configurations of Kissat, CaDiCaL, and CryptoMiniSat. A useful result might be a specialized preprocessing pass, an improved encoding, or a hybrid solver that wins on particular families. A universal speedup of thousands of times is a hypothesis to test, not an implementation requirement.

This package is a development specification. It contains no implemented solver and no measured performance results. Commands under the proposed project interface are interfaces for Codex to implement.

### Start here

Read Sections 2 through 5, then execute M0 and M1. If they pass, implement the smallest useful part of M2 or M3. Keep the later research modules disabled until their prerequisites and correctness gates pass.

Use the accompanying prompts/START_HERE.txt to begin the first Codex session. The benchmark templates are specifications; they contain no downloaded instances or established results.

## 2 Evidence and expectations

### What can be reproduced

The tweet does not supply the benchmark files, generators, seeds, exact constraints, solver configurations, or timing boundaries needed to reproduce its results. Public searches for this plan did not establish a verifiable Frobenius release or its exact benchmark manifest. That does not establish that the solver is unreal.

Maintain three distinct goals:

1. **Exact reproduction:** run the original inputs with documented configurations and comparable timing, if those artifacts become available.
2. **Analogous experiments:** construct transparent examples from similar families and publish their parameters.
3. **General competitiveness:** evaluate a frozen configuration on unseen public SAT benchmarks.

Do not infer an algorithm from a solver name, or an input format from a label such as CMS-C or CMS-X. Treat family names discussed in the conversation as leads for investigation. Transcribe the original image and its numeric cells only after inspecting it directly. Preserve unknown values as unknown.

### A finding that changes the baseline design

CryptoMiniSat already contains sophisticated parity reasoning. Its author reported in September 2026 that matrix limits and XOR recovery settings had suppressed that reasoning in comparisons with XNF solvers; lifting limits and fixing bottlenecks substantially changed his reported results. This is an author's reproduction report, not an independent declaration of the best solver. It makes configuration and capability checks essential. [R09]

The current CryptoMiniSat documentation also uses XLRUP proofs checked by cake_xlrup. Its 5.17 release removed the FRAT writer, renamed the seed option, and changed option ordering rules. Use the pinned release's actual help and API, rather than old examples. [R07] [R08]

### Why large improvements remain plausible

A parity system is a linear system over GF(2), even when its CNF encoding obscures that fact. An algebraic algorithm can avoid search that is difficult for a resolution based engine. Circuit equivalences, small separators, and suitable arithmetic representations can create other large improvements. None of those observations implies efficient solving of arbitrary SAT instances. [R12] [R13] [R16]

The practical research question is which structures can be recognized cheaply, processed correctly, and exploited often enough to pay for detection, conversion, proof generation, and reconstruction.

## 3 Implementation decisions

### Core and interfaces

Use a pinned CaDiCaL C++ library initially. Keep an unmodified backend path as the control configuration. A separate CryptoMiniSat adapter supplies both a competitive baseline and a possible existing CNF-XOR backend.

Begin with a preprocessing layer followed by one complete backend solve. Later, use CaDiCaL's supported external propagator interface for tighter algebraic integration. Plain IPASIR supports incremental solving and assumptions, but does not expose the full trail and explanation interface required for a tightly integrated Gaussian engine. Inspect the pinned external API before designing callbacks. [R10] [R11] [R38]

Use CMake with release and sanitizer configurations. Record compiler, architecture flags, library dependencies, full source commits, and binary hashes. Do not force a language rewrite unless measured limitations justify it.

### Internal representations

Keep an immutable original problem and separate working structures:

- Original clauses or circuit, selected output constraints, assumptions, and input variable map.
- Signed literals and clauses for the CDCL backend.
- A circuit DAG with explicit AND, XOR, NOT or complemented edges, and ITE nodes.
- Canonical XOR rows with a right hand side bit, provenance, and original variable mapping.
- Optional polynomial and pseudo-Boolean stores introduced only in later milestones.
- A transformation log, reconstruction stack, statistics, and certificate references.

Share stable variable identities or explicit translation maps. Each module must know when variables are substituted, eliminated, frozen, or introduced. A module must never continue using a stale variable meaning after another module changes it.

### Initial scope

Support DIMACS CNF first. Then support a documented combinational AIGER subset and explicit circuit queries. Reject unsupported latches, justice/fairness properties, or other sequential features rather than silently interpreting them as combinational SAT. AIGER contains more than a simple AND graph. [R32]

For a preimage query, assert every required output bit and input restriction. For combinational equivalence checking, assert that at least one corresponding output differs. An UNSAT mismatch miter proves equivalence for the stated input domain; a SAT result supplies a counterexample.

### Correctness invariants

1. Every SAT answer has a reconstructed assignment checked against the original problem.
2. Every certified UNSAT answer has a checked certificate covering the original input encoding, assumptions, and transformations.
3. A resource limit produces UNKNOWN or a fallback, never UNSAT.
4. A result under assumptions is not silently promoted to an unconditional result.
5. A learned consequence has a valid derivation or explanation. A satisfiability preserving transformation has the corresponding justification and model lifting obligations.
6. Every optional feature can be disabled independently.
7. Solver behavior must not depend on benchmark filenames, stored answers, generator witnesses, or instance-specific answer caches.

Disabling a module or exhausting its budget must never discard a constraint. Initially keep complete CNF encodings of native XORs in the backend. If an advanced implementation detaches them, restore their encoding or transfer them to another complete reasoning path before disabling the responsible module.

## 4 Comparison design

### Baselines to establish

These release tags were visible on the official release pages when researched. They are candidates for the first build, not a completed lockfile. Resolve full commits and verify builds in M0. [R05] [R06] [R08]

| Baseline | Starting tag | Purpose |
| --- | --- | --- |
| CaDiCaL | rel-3.1.0 | Complete backend and integration control |
| Kissat | rel-4.0.4 | Strong standalone CNF comparator |
| CryptoMiniSat | release/v5.18.0 | Essential parity aware comparator |
| ABC plus a pinned backend | Pin an official commit | Circuit preprocessing comparator |
| Candidate with optional features off | Own recorded commit | Measures wrapper and integration overhead |

For CryptoMiniSat, include default CNF, native CNF-XOR where available, and a separately documented parity focused configuration. Verify that Gaussian reasoning is actually active on a diagnostic input by inspecting statistics. Record matrix dimensions, cutoffs, adaptive disabling, thread count, and relevant build features. A Gaussian-disabled run is an ablation, not the main parity baseline.

ABC provides established AIG optimization and verification techniques; compare against it before claiming that a circuit preprocessing advantage is new. For word-level arithmetic, add Bitwuzla as a separate source-problem baseline when that representation is available. [R21] [R25]

### Three timing regimes

**Identical CNF.** Every solver receives exactly the same CNF bytes. Include the same phases in every wall-clock measurement. This measures solver performance on a fixed encoding.

**End to end source problem.** Every pipeline starts with the same circuit or high-level constraints. Include its encoding, preprocessing, solving, and witness reconstruction. Existing tools may use their appropriate circuit or XOR front ends. This measures useful application performance.

**Library and kernel measurements.** Use a shared, explicitly untimed parsed input and equivalent fresh solver state. Measure construction, loading, preprocessing, solve, and reconstruction separately. Reusing learned clauses makes a different incremental workload and must have its own results.

Never compare an in-process solve-only time with another solver's process startup, parsing, and teardown. If a baseline lacks a comparable library interface, leave that cell unavailable rather than mixing regimes.

### Correctness and certification modes

Maintain a certified mode and an experimental mode. Certified results require checked original models or an accepted original-input proof chain. Experimental results may be useful for development but must show their verification status.

For pure CNF, integrate an existing DRAT/LRAT-compatible checking route first. For XOR reasoning, evaluate a compatible XLRUP checker and its accepted input semantics. A proof about an extracted XOR system does not certify the original CNF unless extraction is also checked. A proof of a residual CNF alone is insufficient when earlier transformations are unjustified. [R16] [R17] [R31]

External propagation does not automatically provide a clausal certificate. A clause implied by Gaussian reasoning need not be a short reverse unit propagation consequence of the original CNF. Proof support is a real milestone.

A separate reference solver can establish the truth of an experimental result. Record that run separately. It does not certify the fast run's derivation. If the product performs a reference re-solve before returning, include its runtime in the product's total latency.

Include proof generation in certified solver runtime. Report checker runtime, checker memory, proof bytes, and model validation time separately under the same policy for all solvers. Check competition format acceptance independently of internal checker compatibility. [R03]

## 5 Milestone overview

The dependency order is deliberate. Some later branches can run independently after the shared interfaces and verification machinery are stable.

| Milestone | Main deliverable | Prerequisite |
| --- | --- | --- |
| M0 | Scope, evidence, environment, pinned dependencies | None |
| M1 | Working solver wrapper and trusted experiment harness | M0 |
| M2 | Correct circuit front end and structural baseline | M1 |
| M3 | Root level XOR recognition and elimination | M1 and relevant M2 input support |
| M4 | Incremental XOR and CDCL cooperation | M3 |
| M5 | Checked algebraic proof path and robust integration | M3; M4 for incremental features |
| M6 | Bounded ANF simplification and ElimLin | M3 and verification interfaces |
| M7 | Bounded XL and local Gröbner experiments | M6 |
| M8 | Cardinality, arithmetic, and finite-field experiments | M2 and verification interfaces |
| M9 | Decomposition, BDD, and symmetry experiments | M2 and verification interfaces |
| M10 | Adaptive selection and search experiments | Several measured working modules |
| M11 | Profiling and machine level optimization | Stable measured hot paths |
| M12 | Frozen evaluation and reproduction report | Selected features pass their gates |

For the first day, target M0 and M1 plus one small, checked circuit or XOR experiment. The full roadmap is a research program spanning multiple development sessions; proof integration and nonlinear algebra may dominate the schedule.

## 6 Foundation milestones

### M0 Establish the project and reproduction contract

**Objective.** Make the comparison executable and identify precisely which tweet claims are currently testable.

Create the repository structure, a dependency lockfile, a benchmark manifest format, and an experiment result format. Use the supplied templates as input specifications. Capture OS, CPU, available memory, compiler, core topology, and accessible performance measurement facilities.

Build the three baseline solvers from official sources. Use release builds for timing and separate debug/sanitizer builds for development. Smoke-test command lines and output parsers, including a known SAT instance, a known UNSAT instance, timeout behavior, and certificate checking.

Record the original post URL if available, the screenshot provenance, and required reproduction artifacts. The exact lane stays disabled until actual input files or a complete generator can be obtained. Continue with analogous instances without waiting for those artifacts.

Set a modest first-session experiment budget. A proposed starting policy is a 15 core-minute screening run, excluding dependency builds and bounded correctness checks. Let the runner estimate worst-case runtime before launching a suite; preserve a configurable cap rather than launching the full competition corpus automatically.

**Exit gate.** A fresh checkout can build the baseline binaries, identify their full commits, run the smoke cases, and emit structured results. Missing original benchmark data is explicitly recorded and does not get fabricated.

**Codex task.** Implement the project skeleton and dependency setup. Inspect each pinned tool's help before defining adapters. Produce a short environment report and an executable smoke comparison.

### M1 Build the complete reference pipeline and harness

**Objective.** Have a usable solver and trustworthy measurements before adding novel reasoning.

Implement a DIMACS reader, the CaDiCaL adapter, model reconstruction interface, independent model validator, timeout handling, and structured result writer. Preserve an original copy for checking. Standard SAT output should remain compatible with conventional solution and value lines; keep diagnostic output separate or properly prefixed. [R03] [R04]

Use an established runner such as BenchExec where supported. If the environment lacks its required Linux controls, implement a bounded subprocess fallback, record the weaker isolation, and verify that timeouts terminate the whole process group. Benchmark tools must account for child processes. [R30]

Create an initial correctness corpus with empty formulas, empty clauses, duplicate and complementary literals, tautologies, unused variable IDs, malformed input rejection, and nontrivial SAT/UNSAT cases. Use exhaustive assignment checking for small generated cases, initially up to about 16 variables within a fixed work budget. Add differential tests against at least two mature solvers. Run sanitizers on these cases, separately from release measurements.

Verify both validator acceptance and rejection: corrupt a known model and a known proof and check that the harness refuses them. A checker crash or timeout produces an unverified result, not a verified one.

Record result status and validation status separately. Crashes, memory failures, malformed output, and wrong answers must remain visible. A configuration with a confirmed wrong answer is disqualified from performance promotion.

**Exit gate.** All bounded correctness cases pass; every reported SAT model is independently checked; baseline UNSAT certificates are checked; raw logs and phase timing survive failures. The disabled-feature candidate has no unexplained large overhead relative to its embedded backend in the comparable regime.

**Codex task.** Complete the reference solver and harness, minimize any discovered counterexample, and add permanent regressions. Produce a first comparison report with actual measured data only.

### M2 Preserve circuit structure and establish its value

**Objective.** Determine how much can be gained before any custom search algorithm.

Implement the documented combinational circuit subset, explicit query constraints, circuit-to-CNF conversion, and an independent original-circuit evaluator. Compare small circuits exhaustively with their encodings. Keep generator witnesses exclusively in the checker.

Add constant propagation, canonical signed literals, commutative operand ordering, structural hashing, dead-cone removal, and exact local AND/XOR/ITE rewrites. Recognize binary literal equivalences through implication graph strongly connected components. Preserve all signs when hashing complemented AIG edges.

Sort operands only for commutative gates such as AND and XOR. Preserve ITE condition, then, and else positions. Recover a gate equivalence from CNF only when its full definition is established; a one-direction encoding is insufficient. Sweeping must use the complete valid defining context.

Use small cuts only under a fixed budget. Six boundary variables are a reasonable starting experiment because a complete truth table fits in 64 bits. Rewriting for fewer nodes is not automatically an improvement in SAT propagation; measure the resulting solve time.

Establish ABC plus backend as an external control. Then test budgeted SAT sweeping: simulation proposes node equivalences; SAT checks the mismatch; only a proved UNSAT mismatch permits a merge. A timeout permits no merge. Equivalence under assumptions must stay scoped to those assumptions. The immutable original circuit remains the final witness oracle. [R21] [R22]

**Measurements.** Front-end time, surviving nodes, XOR preservation, CNF size, candidate equivalences, proved merges, counterexamples, unknown checks, reconstruction time, and total runtime.

**Exit gate.** Structural transformations pass exhaustive small-circuit checks and checked miter tests. At least one family shows a repeatable end-to-end improvement, or the pass stays disabled. The ABC comparison is included.

**Codex task.** Implement inexpensive transformations first. Present separate ablations for hashing, local rewriting, and sweeping. Do not introduce a full new synthesis framework.

## 7 Parity milestones

### M3 Add sound XOR recovery and root elimination

**Objective.** Exploit affine structure at decision level zero before handling backtracking.

Represent an equation as:

$$\bigoplus_{i\in S} x_i=b,\qquad b\in\{0,1\}.$$

Normalize repeated variables by cancellation and fold every negated literal into the right hand side. Distinguish the empty tautology from the empty contradiction. Begin with a transparent packed-bit reference implementation and compare it with an independent simple implementation.

Accept native XOR constraints through an explicit format or API. For CNF input, recover small complete parity patterns and chains of recognized XOR gates. A direct parity relation on k variables can need exponentially many clauses without auxiliary variables; use a linear-sized chain or tree encoding for long parity constraints.

Every recovered equation needs a checked derivation from the input constraints. Initially retain the original clauses and add only validated consequences. Removing clauses or substituting variables requires additional equivalence, proof, and reconstruction support.

Partition independent XOR components. Compute rank, inconsistency, units, and signed equivalences with Gaussian elimination. Benchmark controlled density, rank, dimensions, component count, and fill-in. Compare a straightforward bitset kernel with a mature dense GF(2) implementation before adding SIMD or elaborate sparse machinery. [R12] [R13]

On mixed inputs, commit only entailed consequences or sound substitutions. Do not fix free variables from an arbitrary satisfying linear assignment: a different linear assignment may be needed to satisfy the remaining clauses. A pure-XOR model is a whole-problem answer only if every remaining constraint is also satisfied.

Use an XOR row-combination certificate for the pure linear engine. To certify a CNF result, additionally verify the recovered rows against the original CNF. Keep these proof obligations separate.

Preserve the derivation of every root assignment and substitution used in elimination. A row certificate must replay these justifications instead of treating substituted values as new axioms.

**Ablations.** Backend only; native XOR backend; extraction only; root elimination; extraction plus elimination. Give CryptoMiniSat both CNF and native XOR opportunities as appropriate.

**Exit gate.** Canonicalization and elimination agree with exhaustive checks on small systems. Every inferred unit/equivalence is valid. Pure XOR models and contradictions are independently checked. Feature cost and benefit are measured on held-out development seeds.

**Codex task.** Implement root-only algebra first. Do not touch the CDCL search trail until this module passes.

### M4 Integrate XOR propagation with CDCL

**Objective.** Make linear reasoning useful after decisions create additional consequences.

Use the supported external propagator interface or a clearly isolated backend modification. Handle assignment notifications, decision levels, backtracks, propagations, conflicts, reason requests, and final model checks. Observed variables and inprocessing behavior must follow the actual backend contract. [R10] [R11]

Freeze or observe externally managed variables as the pinned API requires. Permit elimination or replacement only when the integration receives and correctly applies the corresponding transformation.

Start with rebuilding or checkpointing matrix state at well-defined points as a correctness reference. Then compare incremental updates and undo logs against that reference. Preserve row origins and the assumptions used during substitution.

For a propagation l implied by current true assignments a1 through ak, produce the explaining clause:

$$\neg a_1\lor\cdots\lor\neg a_k\lor l.$$

A conflict explanation omits l. Each explanation must be entailed by the original constraints together with registered, justified definitional extensions, with all conditional dependencies represented. Keep the required reason data alive until the backend no longer needs it.

Process only affected matrices. Experiment with sparse/dense switching, lazy scheduling, matrix splitting, and adaptive disabling. Base the policy on measured work and useful deductions. Avoid repeatedly visiting every matrix for each trail update. Published CNF-XOR architectures are useful references for the interaction between inprocessing and algebra. [R14] [R15]

**Correctness risks.** Stale pivots after backtracking; accidental global use of a conditional equation; lost assignments after preprocessing; explanations using the wrong literal polarity; cyclic propagation; and an algebra module accepting a candidate model that violates its constraints.

**Exit gate.** Incremental trace fuzzing passes against the rebuild reference and mature solvers. Explanations pass independent checks on bounded cases. The feature improves a meaningful mixed XOR/CNF family after including callback and explanation overhead.

**Codex task.** Add one interaction at a time. Optimize undo only after the simple reference integration is stable. Keep an experiment in which the same equations are handled by native CryptoMiniSat.

### M5 Complete the checked algebraic path

**Objective.** Make the selected parity improvements eligible for certified performance claims.

Choose and implement a complete proof route: reuse an existing checked XOR-capable backend; emit compatible XOR proof steps; or construct an extended clausal proof. Evaluate implementation cost and proof size before committing to the most elaborate route.

Check input IDs, extracted XOR origins, row combinations, clauses learned from algebra, introduced variables, and preprocessing transformations. If the solver starts from a circuit, also establish that its input CNF or native constraints represent the asserted circuit query.

The CryptoMiniSat/XLRUP/cake_xlrup route is a useful existing reference. Earlier FRAT-XOR tooling remains relevant to compatible older proof producers, but must not be assumed to match a current producer. Plain external propagation plus an unmodified backend proof writer is not sufficient by itself. [R07] [R16] [R17]

Run adversarial proof tests, including altered signs, deleted essential steps, wrong input hashes, and assumption mismatches. Each mutation should be rejected where it invalidates the proof. Measure proof generation and checking separately.

**Exit gate.** Selected features produce independently checked certificates against the original instance. Uncertified features remain explicitly experimental. At least one nontrivial original-CNF XOR contradiction is certified through the full extraction and inference chain.

**Codex task.** Document the trust boundary and implement the smallest complete proof path. Never hide a reference re-solve inside a fast solver timing.

## 8 Nonlinear algebra milestones

### M6 Introduce bounded ANF simplification and ElimLin

**Objective.** Learn useful consequences from nonlinear polynomial structure without expanding entire circuits.

Use algebraic normal form, or ANF, over the Boolean quotient ring:

$$\mathbb F_2[x_1,\ldots,x_n]/\langle x_1^2+x_1,\ldots,x_n^2+x_n\rangle.$$

Each monomial is square-free, and identical monomials cancel in pairs. Keep intermediate circuit variables to control expression growth. The Boolean ring representation and ZDD-based implementations are documented in PolyBoRi and Sage. [R20]

Start with constants, units, signed equivalences, substitution, and simple product consequences. A product equal to one forces each factor to one; a product equal to zero does not identify which factor is zero.

Implement bounded ElimLin: eliminate a coefficient matrix whose columns represent monomials, extract equations that are genuinely linear in original variables, substitute these equations, and repeat while useful progress fits the budget. Bosphorus is an important existing reference for cooperation between ANF and CNF reasoning. Compare with it before treating the combination as novel. [R18] [R19]

A small regression example is:

$$x+y+z=0,\qquad xy+yz+1=0.$$

Substituting x = y + z and reducing y squared to y gives y + 1 = 0. The resulting deductions are y = 1 and x + z = 1. This is a test of nonlinear simplification, not a performance benchmark.

Treating monomials as independent matrix columns is a relaxation. A consistent relaxed system is not a SAT witness. For example, independent columns could satisfy x = 0 and xy = 1, although no Boolean assignment can. Restore product semantics before returning SAT.

Track the derivation of each learned equation. Conditional substitutions must carry assumptions, and any imported CDCL lemma must have the right scope. Stop on time, degree, monomial count, matrix size, or memory limits.

**Exit gate.** Small polynomial systems agree with exhaustive Boolean evaluation. Derived facts have checked provenance. The module improves unseen development cases beyond GF(2) alone. Disabling it restores the previous solver.

**Codex task.** Implement a small reference polynomial store and bounded ElimLin. Measure monomial growth and useful deductions before attempting more advanced algebra.

### M7 Evaluate XL and local Gröbner methods

**Objective.** Test stronger nonlinear inference where low degree or small support makes it affordable.

Implement an optional Macaulay or XL experiment: multiply selected input equations by selected monomials, reduce with Boolean field equations, and eliminate the resulting coefficient matrix. First try degree two where relevant; then a separately budgeted degree-three experiment. Learn only justified consequences. An incomplete computation that finds no contradiction is inconclusive.

Keep local cones or components small. As initial engineering limits, try a maximum of 20,000 rows, 20,000 monomials, 64 MiB for all algebra data including provenance, and 100 ms per invocation. These are configurable pilot limits, not claims of optimal settings. Cheap instances should bypass the module; a 100 ms preprocessing allowance would overwhelm a microsecond solve.

Explain memory forecasts before allocating. A dense matrix alone needs approximately rows times columns divided by eight bytes; indices, pivots, provenance, and temporary copies add to that. The number of square-free monomials of degree at most d is the sum of binomial coefficients from degree zero to d.

Next compare an established Boolean Gröbner implementation on small nonlinear cones, S-box-sized relations, or selected arithmetic components. Test monomial ordering and variable elimination strategies as separate factors. Avoid implementing F4/F5 from scratch until this experiment demonstrates a concrete gap. ZDD storage is another measurable representation choice. [R19] [R20]

Also consider bounded polynomial factorization or case splitting when it exposes smaller subproblems. Each branch must preserve complete coverage; failure to solve one branch cannot justify a global answer.

**Ablations.** ANF only; ElimLin; bounded XL; local Gröbner; each combined with the same backend. Compare certified and experimental overhead honestly.

**Exit gate.** Every retained consequence passes independent checks, memory limits are enforced, and at least one target family shows repeatable net benefit. A branch that produces no useful deductions within its budget stays experimental.

**Codex task.** Write the hypothesis and stopping rule first. Implement one bounded variant, run its ablation, and record the result even if it loses.

## 9 Additional mathematical experiments

### M8 Add cardinality and arithmetic reasoning selectively

**Objective.** Preserve information that parity alone discards.

Start from explicit cardinality or pseudo-Boolean constraints, or from conservatively recognized complete encodings. Compare sequential counters, totalizers, cardinality networks, BDD encodings, and binary arithmetic encodings on the same source constraints. Smaller CNF size is not the sole objective; propagation strength and total solve time matter. [R23]

An initial native propagator can use exact slack bounds and explaining clauses. Full cutting-plane learning is a separate research branch. Use checked integer arithmetic or arbitrary precision for coefficients where overflow is possible. VeriPB provides a relevant proof language and checker; integration still needs explicit derivations and input mapping. [R24]

For full adders, preserve the exact integer relation:

$$a+b+c_{\mathrm{in}}=s+2c_{\mathrm{out}}.$$

Its parity consequence alone omits carry information. Recognize adders, comparators, and multiplication fragments only when their semantics are established. Preserve bit width, signedness, truncation, and modular overflow. Compare word-level problems with a pinned Bitwuzla configuration as well as the CNF backends. [R25]

Two later branches are worthwhile:

- **Polynomial arithmetic verification:** use SAT to validate difficult local replacements and algebra to prove suitable arithmetic identities. AMULET demonstrates this approach for multiplier verification. This task is distinct from recovering unknown factors from a product. [R26]
- **Other finite fields:** if the source really contains variables over GF(p) or GF(2^k), test native linear operations and faithful encodings. A linear system over the full field is tractable, but extra Boolean/domain restrictions and nonlinear products can restore combinatorial difficulty. Do not infer field semantics from a benchmark name.

**Exit gate.** Recovered arithmetic relations are checked on small widths and independently generated examples. Overflow and width errors are covered. A benefit remains after source conversion and proof costs.

**Codex task.** Choose one narrow experiment, preferably an encoding comparison or recognized full-adder propagation, before building a general arithmetic engine.

### M9 Test decomposition and symbolic reasoning

**Objective.** Solve tractable pieces and reduce the interface left to general search.

Begin with connected components of the complete constraint hypergraph, including CNF, XOR, polynomial, and PB constraints. A conjunction of variable-disjoint components is SAT exactly when all components are SAT; combine their checked assignments. A single UNSAT component suffices for UNSAT. Preserve a justification for any transformation that created the decomposition.

Detect pure 2-SAT, Horn, affine XOR, and very small residual components. Apply a dedicated algorithm only after checking all relevant constraints and assumptions. Mixed formulas need a sound interface to the complete engine.

Then investigate small separators, bounded conditioning, cached components, BDD elimination, and low-width dynamic programming. BDD size can grow exponentially and depends on variable order; impose node, memory, and elapsed-time budgets. A useful initial BDD experiment caps the structure at 100,000 nodes and a small fraction of the per-instance budget. Hybrid SAT/BDD work supplies a reference design. [R27]

For symmetry, use verified automorphisms or an established preprocessor. Symmetry-breaking predicates preserve existence of a solution, but need not be implied clauses. They therefore require their own satisfiability-preservation and proof treatment. [R28]

Optionally test abstraction refinement: start from a justified relaxation, check candidate models against the original, and add valid refinements for spurious candidates. An UNSAT result transfers from a relaxation only when every original solution is guaranteed to satisfy the relaxation. Document that direction explicitly.

**Exit gate.** Component combination and symbolic transformations pass original-model and certificate checks. Tests include deliberately entangled negative cases where a naive decomposition would be wrong.

**Codex task.** Finish exact components first. Choose one bounded symbolic extension from measured residual structure.

## 10 Selection and performance milestones

### M10 Select methods using evidence

**Objective.** Pay for expensive reasoning only when the input warrants it.

Begin with a simple deterministic feature policy. Useful features include XOR fraction, component size, matrix density and fill-in, nonlinear gate count, estimated separator size, clause distribution, and the success rate of earlier passes.

Compare the following policies using the same total budget: always off, always on, fixed small allowance, and adaptive allowance. Charge feature extraction and every attempted method to the solve time. Avoid filename- or instance-ID-based selection.

Test algebra-aware branching only after observing a bottleneck. Candidate policies include choosing a variable that linearizes many products, branching on a small interface between components, or choosing a decision with high predicted propagation. Retain conventional branching as the control.

Add bounded stochastic local search for SAT-heavy families only if it improves the measured distribution. Verify every candidate assignment. Failure to find one is inconclusive. A later cube-and-conquer experiment may combine lookahead partitioning with CDCL; certify coverage and every UNSAT cube before reporting global UNSAT. [R25] [R36]

Keep parallel portfolios in a separate track. Report core count, memory, wall time, and CPU work. Share clauses only with valid variable mappings and assumption scope. Do not compare a many-core candidate to one-core baselines as a pure algorithmic speedup.

**Exit gate.** The policy beats a fixed simple configuration on development data, respects a predeclared regression budget, and can be frozen before the final evaluation. A learned selector is optional later work and must be trained without final holdout leakage.

**Codex task.** Implement a small transparent policy and log every decision. Add machine learning only if simple rules leave a measured opportunity.

### M11 Optimize demonstrated hot paths

**Objective.** Reduce machine work after algorithmic improvements are established.

Profile representative winning and losing instances. Separate parsing, allocations, clause propagation, matrix elimination, explanation construction, preprocessing, reconstruction, and proof writing. Preserve profiles with their build and input hashes.

Prioritize compact literals and indices, arena allocation, contiguous storage, efficient watched structures, avoiding repeated scans, bit packing, sparse/dense thresholds, and buffered output. Add SIMD only to a demonstrated suitable kernel with a portable scalar fallback. Compare compiler optimization, link-time optimization, and profile-guided optimization using development workloads.

Run a correctness comparison after every structural performance change. SIMD masking, out-of-bounds accesses, uninitialized bits, integer overflow, and stale references are high-value sanitizer and boundary-test targets. Keep sanitizer overhead outside performance results.

Use fresh-state batches for sub-millisecond operations. Accumulate enough elapsed time to measure the kernel, rather than interpreting rounded zero values. Measure both overhead reduction and search-work reduction: conflicts, decisions, propagations, row operations, and bytes touched can explain why runtime changed.

**Exit gate.** A change produces a repeatable improvement beyond run-to-run noise on its target workload, with no correctness failures or unexplained large regressions. Avoid a rewrite motivated only by a single lucky timing.

**Codex task.** Choose the largest measured hot path and optimize one cause. Provide before/after profiles and the matching regression results.

### M12 Freeze and evaluate

**Objective.** Produce an auditable answer to how close the solver comes to the tweet.

Freeze candidate source, baseline source, compiler configuration, feature settings, suite manifest, seeds, limits, and scoring rules. Evaluate the preselected holdout without tuning on its results. If it is used for subsequent tuning, label it development data and reserve a new holdout.

Produce separate reports for identical CNF, source-problem pipelines, and kernel measurements. Include all failures and all instances from the frozen manifest. Publish the raw rows behind charts and explain exclusions.

If original tweet artifacts become available, run a distinct exact-reproduction report. Check each input hash, query definition, encoding, baseline version, and timing boundary. Without those artifacts, say that the results concern analogous families. Different hardware prevents a clean absolute-millisecond comparison; same-machine speed ratios against the same baselines are more informative but still do not reconstruct a missing original experiment.

For a broad comparison, include a frozen selection from official SAT Competition data, then scale to the full selected set if resources permit. The 2026 main track documents 300–600 instances, a 5,000-second timeout, a 32 GB memory limit, PAR-2 scoring, and SAT/UNSAT certificates. Future competition rules and deadlines must be checked separately. [R01] [R02]

**Exit gate.** Another person can rebuild the software, obtain or regenerate the inputs, run the published commands, validate the answers, and reconstruct the report. Claims name the exact suite, configuration, resource budget, and certification level.

**Codex task.** Prepare the reproducibility package and state the strongest conclusion supported by the data, including families where the candidate loses.

## 11 Benchmark suite specification

### Exact tweet suite

Keep this suite empty until the original artifacts are available. Required fields are original post and image references, instance files or generator source, parameter values, seeds, source constraints, encodings, solver versions, flags, hardware, timing definition, timeout, repetitions, proof mode, and raw results if available.

The screenshot alone is not an executable benchmark. Do not fabricate missing test cases to fit its reported times.

### Proposed 30 case analogue

This is a newly designed starter suite. Its counts and parameters do not claim to reconstruct the tweet. Publish a numbered manifest before measuring and preserve cases that turn out to be difficult.

| Family | Cases | Main variation |
| --- | --- | --- |
| Pure affine XOR | 4 | SAT/UNSAT, rank, sparse/dense structure |
| Graph based Tseitin parity | 4 | Two sizes with consistent/inconsistent charges |
| Mixed XOR and nonlinear gates | 4 | Coupling and nonlinear gate fraction |
| Circuit equivalence | 4 | Equivalent and inequivalent pairs with varied structural similarity |
| Arithmetic circuits | 4 | Adder equivalence, multiplier equivalence, constrained product queries |
| Reduced hash constraints | 4 | Rounds, free inputs, and constrained outputs |
| Cardinality and graph constraints | 3 | Counting, coloring, or pigeonhole structure |
| General CNF controls | 3 | Public fixtures or documented random formulas |

Use independent generation seeds. For families with natural SAT/UNSAT constructions, include both. Otherwise establish status with a checker or retain UNKNOWN. A mutation of a SAT instance is not automatically UNSAT.

For pure XOR, vary rank independently of variable count and include inconsistent linear combinations. For Tseitin formulas, use connected graphs and verify the charge construction; the graph topology should vary, rather than repeating one family with renamed variables.

For circuit equivalence, include unrelated structures computing the same function, small differences with real witnesses, complemented outputs, and multiple outputs. A rewritten copy with identical internal structure can be much easier than a general equivalence instance.

For product constraints, specify operand widths, full versus truncated product, signedness, oddness restrictions, and exclusion of trivial factors where intended. Verify that the question cannot be answered by a missing output assertion or the unintended factorization 1 times N.

For SHA-256-related cases, record the number of rounds, whether the target is a compression state or digest, message length, padding, endian conventions, fixed and free input bits, constrained output bits, initial chaining value, and whether a witness was planted. Validate the full reference implementation with standard test vectors before deriving reduced-round instances. A reduced-round or underconstrained query is not a full SHA-256 preimage result. [R33] [R34]

CNFgen is a useful existing generator for standard CNF families. Inspect and pin its current commands instead of guessing a CLI. Store the independent source problem alongside every encoding. [R35]

### Broader suites and limits

Use these as proposed development tiers, not official competition settings except where explicitly stated.

| Tier | Suggested cap per instance | Purpose |
| --- | --- | --- |
| Smoke | 1–2 seconds | Input, output, certificate, and runner checks |
| Analogue | 30 seconds | Small fixed structured comparison |
| Development | 300 seconds | Larger scaling and regression experiments |
| Confirmation | Up to 5,000 seconds | Frozen public holdout and eventual broad comparison |

Start with one thread and an explicit memory cap supported by the machine. For local development, 8 GiB may be a practical starting point; report it. Use comparable limits for all solvers, and match the official envelope only when running a comparison that requires it.

Build a development scaling grid over sizes, densities, ranks, nonlinear fractions, and topology. Reserve unseen seeds and larger sizes, and keep some source families wholly out of tuning. Separate near-duplicate encodings and related generator seeds together when splitting.

The worst-case compute bill is material: 300 instances times 5,000 seconds is about 416.7 core-hours per configuration, before proof checking or repetitions. Screen cheaply, estimate each expanded run, and use an explicit total budget.

## 12 Measurement and promotion rules

### Environment and repeated runs

Record CPU model, OS, compiler, build flags, memory, core affinity, SMT configuration, and frequency policy. On the main sequential lane, use one physical core without a competing workload on its SMT sibling. Interleave or randomize solver order to reduce drift, and keep the order reproducible.

For cheap instances, run multiple independent repetitions. For tiny library kernels, use enough fresh-state iterations to accumulate at least roughly 200 ms per batch and repeat batches. Report median and dispersion. Do not retain learned clauses between independent SAT trials. If construction is excluded from kernel timing, measure it separately and exclude equivalent work for every comparator.

For long runs, use a predeclared small seed set or single-run protocol appropriate to the budget. Repetitions are not independent new problem instances. Keep per-seed results and avoid presenting only the fastest seed.

### Scores and censored measurements

Use elapsed wall time for the local solver limit T and measured solver time t. Give validation a separate explicit resource budget, initially 60 seconds per certificate in smoke/analogue runs and a configurable larger limit for confirmation. Apply the same checker budget policy to all comparators. The checker may finish after the solver deadline without changing the solver runtime.

For this policy, the proposed validated PAR-2 sum is:

$$\mathrm{PAR2}=\sum_i \bigl(s_i t_i+(1-s_i)\,2T\bigr).$$

Set $s_i=1$ when the solver finishes within $T$ and its answer passes validation; set $s_i=0$ otherwise. An unsolved instance therefore contributes twice the timeout.

An answer with a checker timeout, crash, or unresolved verification remains UNVERIFIED and does not count as a validated solve. Keep certification failures, solver crashes, and memory failures as separate counts; they contribute the unsolved penalty in this local score. A confirmed wrong answer disqualifies the configuration; it is not merely another timeout. State whether a displayed score is a sum or a mean. Official competition scoring must follow that competition's rules.

With repeated runs, calculate the suite score for each full repetition first and report its median and range. Do not create an artificial run by choosing the best time independently for every instance.

Report validated solved count split into SAT and UNSAT, PAR-2, timeouts, memory failures, crashes, verification failures, per-family scores, peak memory, proof size, and checker cost. Plot paired runtimes, solved-count curves, and runtime against size for each important family.

Compute geometric speedup only on mutually solved, validated cases within the same timing regime, state the subset size, and also report the full-suite score. If a baseline times out at T while the candidate finishes at t, its runtime ratio is known only to exceed T divided by t in that run. A PAR-2 ratio is a ranking-score ratio, not a measured average runtime speedup.

Never divide by rounded 0.00 ms. Preserve raw precision and use a clearly stated lower measurement bound where necessary. A curve that looks polynomial over a few sizes is not a complexity proof.

### Feature promotion

Before each experiment, write its hypothesis, target families, expected failure cases, comparison baseline, resource limit, and success criterion.

A proposed default gate is a repeatable improvement of at least 10 percent in target development PAR-2, or additional validated solved instances, with no correctness failures. For a general default configuration, target no more than a 5 percent PAR-2 regression and no loss in solved count on the regression suite. These thresholds are project policy, not a statistical theorem. Adjust them before looking at the relevant results.

If a feature helps only a narrow family or exceeds the regression budget, retain it as an explicit specialized profile or disable it. Use paired uncertainty estimates, preferably resampling by instance or family, when differences are small. Do not spend a large tuning budget chasing noise.

## 13 Mathematical reference and pitfalls

### Gate equations

In the Boolean quotient ring, addition is XOR and multiplication is AND.

| Relation | Polynomial equation equal to zero |
| --- | --- |
| z equals NOT x | z + x + 1 |
| z equals x XOR y | z + x + y |
| z equals x AND y | z + xy |
| z equals x OR y | z + x + y + xy |

Keeping one variable per gate prevents immediate expansion of an entire circuit into a large polynomial. It does not remove its nonlinear constraints.

### Frobenius identities

In characteristic two, squaring distributes over addition. In the Boolean quotient ring every polynomial function satisfies f squared equals f. Repeated squaring therefore does not supply a general method for removing nonlinear products or producing independent new equations.

Over GF(2^k), squaring is linear over GF(2) in a fixed basis. That can be useful for genuine extension-field structure. Multiplication of two unknown field elements still involves nonlinear relations among their bits.

Integer addition modulo 2^w has carry semantics and differs from addition in GF(2^w). Confusing the two produces a different problem. These mathematical facts do not identify the private Frobenius solver's actual technique.

### Stronger proof systems

XNF represents disjunctions of affine parity equations, which is more general than conjoining ordinary CNF clauses with XOR constraints. Resolution over parity and parity branching are credible later research directions. Xorcle is a published proof-of-concept in this area, but its selected benchmark comparisons should be read alongside the CryptoMiniSat reproduction discussion. Treat it as a research branch, not settled evidence of a universal lead. [R29] [R09]

Extended resolution and bounded variable addition can introduce useful shared expressions and shorten proofs. Such transformations need explicit fresh-variable definitions and proof support. A shorter proof system does not automatically provide an efficient heuristic for finding those proofs.

### Additional ideas to keep bounded

Backdoor search, lookahead, failed-literal probing, local interpolation, component caching, and adaptive elimination orders can complement the main architecture. Use existing backend capabilities first and test a concrete hypothesis before adding another engine.

Walsh/Fourier representations, tensor contraction, and exhaustive bit-parallel evaluation may help very small supports or low-width structures. They are low-priority experiments unless the target representation reveals a specific advantage; whole-formula representations can grow exponentially.

GPU and distributed work should follow evidence of sufficiently large batchable kernels. Irregular search, transfer cost, and proof production can dominate. Keep the initial one-core comparison intact.

No finite plan covers every possible SAT algorithm. The roadmap prioritizes the principal algebraic and structural families that can be turned into bounded, testable experiments.

## 14 Repository and experiment contracts

### Proposed project files

| Path | Responsibility |
| --- | --- |
| src/frontend/ | DIMACS, circuit parsing, explicit query semantics |
| src/ir/ | Stable variables, signed gates, clauses, XOR rows |
| src/backend/ | Pinned solver adapters |
| src/algebra/ | GF(2), ANF, optional bounded nonlinear modules |
| src/proof/ | Provenance and certificate emission |
| src/model/ | Reconstruction to original variables |
| tools/validate/ | Independent model and certificate checks |
| tools/bench/ | Runner, manifests, aggregation, charts |
| benchmarks/ | Source definitions, hashes, suite manifests |
| tests/ | Regressions, bounded oracles, API traces |
| docs/ | Decisions, experiment hypotheses, method descriptions |
| results/ | Immutable run manifests, raw logs, derived reports |

### Proposed command interface

These commands are a contract to implement, not commands already supplied by this package.

~~~sh
cmake --preset release
cmake --build --preset release
cmake --preset debug
cmake --build --preset debug
ctest --preset debug
python tools/bench/run.py --suite smoke --config baselines
python tools/bench/run.py --suite analogue30 --config xor_root
python tools/bench/report.py --run-dir results/<recorded-run>
~~~

The runner must refuse unresolved input paths, missing hashes, incompatible timing regimes, and incomplete baseline configurations. A missing solver is reported as unavailable. It must never produce a plausible-looking synthetic measurement in its place.

### Instance manifest fields

Store instance ID, file hash, source URL, source family, generator commit, generator seed, exact semantic parameters, format, original source hash, encoding commit, split, and expected status only when supported by a witness or checked certificate.

Do not expose expected status or stored witnesses to the candidate process. The harness may hold them for checking. Preserve original source and encoding hashes separately.

### Run fields

Store run ID, instance hash, solver and dependency commits, binary hash, build flags, full argument vector, seed, thread count, affinity, limits, status, exit code, wall time, CPU time, peak memory, available phase times, proof bytes, validation result, checker commit, checker time, and raw log locations.

Use null for an unavailable measurement and include a reason. Zero means a measured zero or an explicitly absent phase, not missing instrumentation.

### Correctness tests worth maintaining

Use bounded exhaustive oracles, differential checks, original-model validation, proof checking, and API trace fuzzing. CaDiCaL's own testing setup is a useful example of testing solver usage as well as formulas. [R37]

Metamorphic transformations should include consistent variable renaming, polarity flips, clause and literal reordering, duplicate and tautological clauses, sound fresh gate definitions, native XOR versus independently generated CNF, and equivalent circuit rewriting.

Add incremental assumptions only after one-shot behavior is stable. Test repeated solves, contradictory assumptions, assumption clearing, interruption, and clauses added between queries. Every minimized failure becomes a permanent regression.

## 15 Working with Codex

Give Codex one milestone or one experimental hypothesis at a time. Require a runnable result, measured evidence, and a short explanation of the next decision.

Use this loop:

1. State the mathematical hypothesis and its scope.
2. Implement the smallest correct version behind a feature flag.
3. Validate against an independent oracle or certificate route.
4. Compare with the disabled-feature control and strong external baselines.
5. Inspect both wins and regressions; explain whether work, representation, or overhead changed.
6. Keep, revise, or disable the feature and record the decision.

When work can proceed in parallel, separate ownership: one task develops the algorithm, another reviews semantics and certificates, and another manages benchmarking. Freeze source before running comparative performance tests. Avoid simultaneous competing benchmarks on the same measurement core.

At the end of each milestone, record completed behavior, exact commands, correctness evidence, a small result table, unresolved limitations, source commit, and the next milestone. A negative experiment is a useful outcome when it rules out an expensive direction.

### First session deliverables

By the end of the first session, aim to have pinned baseline builds, a working CaDiCaL wrapper, independent model checking, at least one working UNSAT checker, a small smoke suite, structured raw results, and a clear choice of the first circuit or XOR experiment.

The first informative speed experiment is likely root-level XOR reasoning on controlled parity systems or structural simplification on explicit circuits. Compare each with a baseline already capable of exploiting the same structure.

## 16 Sources and reading order

All links below are primary project documentation, official benchmark material, or research publications. Release candidates and current interfaces were checked for this plan on 22 November 2026; resolve exact versions again when building.

### Start with these sources

- [R01] SAT Competition 2026 track definitions and resource limits.
- [R02] Official 2026 benchmark manifests and solver source downloads.
- [R03] Official output and certificate requirements.
- [R04] Official DIMACS input and sanitization requirements.
- [R05] CaDiCaL release history.
- [R06] Kissat release history.
- [R07] CryptoMiniSat project documentation and current proof examples.
- [R08] CryptoMiniSat release history and interface changes.
- [R09] Mate Soos, CryptoMiniSat on XNF Benchmarks Revisited, September 2026.
- [R10] CaDiCaL C++ interface, including external propagators.
- [R11] Fazekas and colleagues, IPASIR-UP User Propagators for CDCL, SAT 2023.

### Algebra and proof integration

- [R12] Albrecht, Bard, and Pernet, Efficient Dense Gaussian Elimination over the Finite Field with Two Elements.
- [R13] Laitinen, Junttila, and Niemelä, Conflict-Driven XOR-Clause Learning, SAT 2012.
- [R14] Soos and Meel, BIRD Engineering an Efficient CNF-XOR SAT Solver, AAAI 2019.
- [R15] Soos, Gocht, and Meel, Tinted Detached and Lazy CNF-XOR Solving, CAV 2020.
- [R16] Soos and Bryant, Proof Generation for CDCL Solvers Using Gauss-Jordan Elimination, 2022.
- [R17] FRAT-XOR and cake_xlrup project.
- [R18] Choo and colleagues, Bosphorus Bridging ANF and CNF Solvers, DATE 2019.
- [R19] Bosphorus implementation.
- [R20] Sage and PolyBoRi Boolean polynomial documentation.

### Structural and alternative reasoning

- [R21] Berkeley ABC synthesis and verification documentation.
- [R22] Biere, Järvisalo, and Kiesl, Preprocessing in SAT Solving, Handbook of Satisfiability, 2021.
- [R23] Sinz, Towards an Optimal CNF Encoding of Boolean Cardinality Constraints, CP 2005.
- [R24] VeriPB proof format overview.
- [R25] Bitwuzla engine and preprocessing options.
- [R26] Kaufmann, Biere, and Kauers, SAT Computer Algebra Multipliers, 2019.
- [R27] Subbarayan, Bordeaux, and Hamadi, On Hybrid SAT Solving Using Tree Decompositions and BDDs, 2006.
- [R28] Heule, Hunt, and Wetzler, Expressing Symmetry Breaking in DRAT Proofs.
- [R29] Beame and Sun, Extending CDCL to Disjunctions of Parity Equations, 2026.

### Measurement and semantic references

- [R30] BenchExec reliable benchmarking framework.
- [R31] DRAT-trim proof checking tools.
- [R32] AIGER format and reference tools.
- [R33] NIST FIPS 180-4, Secure Hash Standard, August 2015 edition.
- [R34] NIST secure hashing validation and test-vector resources.
- [R35] CNFgen standard CNF family generators.
- [R36] Heule and colleagues, Cube and Conquer Guiding CDCL SAT Solvers by Lookaheads.
- [R37] CaDiCaL testing documentation.
- [R38] Original IPASIR interface contract.

[R01]: https://satcompetition.github.io/2026/tracks.html
[R02]: https://satcompetition.github.io/2026/downloads.html
[R03]: https://satcompetition.github.io/2026/output.html
[R04]: https://satcompetition.github.io/2026/benchmarks.html
[R05]: https://github.com/arminbiere/cadical/releases
[R06]: https://github.com/arminbiere/kissat/releases
[R07]: https://github.com/msoos/cryptominisat
[R08]: https://github.com/msoos/cryptominisat/releases
[R09]: https://www.msoos.org/2026/09/cryptominisat-on-xnf-benchmarks-revisited/
[R10]: https://github.com/arminbiere/cadical/blob/master/src/cadical.hpp
[R11]: https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.SAT.2023.8
[R12]: https://arxiv.org/abs/1111.6549
[R13]: https://users.ics.aalto.fi/tjunttil/publications/LaitinenJunttilaNiemela_SAT2012_proofs.pdf
[R14]: https://www.cs.utoronto.ca/~meel/Papers/aaai19-sm.pdf
[R15]: https://www.cs.toronto.edu/~meel/Papers/cav20-sgm.pdf
[R16]: https://www.cs.cmu.edu/~bryant/pubdir/pos22.pdf
[R17]: https://github.com/meelgroup/frat-xor
[R18]: https://arxiv.org/abs/1812.04580
[R19]: https://github.com/meelgroup/bosphorus
[R20]: https://doc.sagemath.org/html/en/reference/polynomial_rings/sage/rings/polynomial/pbori/pbori.html
[R21]: https://people.eecs.berkeley.edu/~alanmi/abc/abc.htm
[R22]: https://fmv.jku.at/papers/BiereJarvisaloKiesl-SAT-Handbook-2021-Preprocessing-Chapter-Manuscript.pdf
[R23]: https://www.carstensinz.de/papers/CP-2005.pdf
[R24]: https://veripb.org/overview.html
[R25]: https://bitwuzla.github.io/docs/cpp/enums/option.html
[R26]: https://fmv.jku.at/papers/KaufmannBiereKauers-Vampire19.pdf
[R27]: https://www.microsoft.com/en-us/research/publication/on-hybrid-sat-solving-using-tree-decompositions-and-bdds/
[R28]: https://www.cs.cmu.edu/~mheule/publications/sbp.pdf
[R29]: https://arxiv.org/abs/2605.15002
[R30]: https://github.com/sosy-lab/benchexec
[R31]: https://github.com/marijnheule/drat-trim
[R32]: https://fmv.jku.at/aiger/
[R33]: https://nvlpubs.nist.gov/nistpubs/FIPS/NIST.FIPS.180-4.pdf
[R34]: https://csrc.nist.gov/projects/cryptographic-algorithm-validation-program/secure-hashing
[R35]: https://github.com/MassimoLauria/cnfgen
[R36]: https://www.cs.cmu.edu/~mheule/publications/cube.pdf
[R37]: https://github.com/arminbiere/cadical/blob/master/test/README.md
[R38]: https://github.com/biotomas/ipasir/blob/master/ipasir.h
