#include "backend.hpp"
#include "algebra/propagator.hpp"
#include "walk.hpp"
#include "xor_certificate.hpp"

#include <cadical.hpp>

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <iterator>
#include <memory>
#include <ostream>
#include <stdexcept>

namespace {
using Clock = std::chrono::steady_clock;
double seconds(Clock::time_point start, Clock::time_point end) {
    return std::chrono::duration<double>(end - start).count();
}

void add_clause(CaDiCaL::Solver& solver, std::span<const int> clause) {
    for (const int lit : clause) {
        solver.add(lit);
    }
    solver.add(0);
}

bool eligible_initial_walk(const Cnf& formula, const SolveOptions& options) {
    if (options.native || options.mode != parity::Mode::off || formula.variables < 128 ||
        formula.variables > 2048 || !formula.xors.empty()) {
        return false;
    }
    const auto vars = static_cast<std::size_t>(formula.variables);
    const auto count = formula.literals.size() / 4;
    if (formula.literals.size() % 4 || count > 5 * vars || count * 10 < 38 * vars) {
        return false;
    }
    for (std::size_t i = 0; i < formula.literals.size(); ++i) {
        if ((formula.literals[i] == 0) != (i % 4 == 3)) {
            return false;
        }
    }
    return true;
}

int solve_in_stages(CaDiCaL::Solver& solver, std::span<const int> assignment, std::int64_t conflict_limit,
                    std::int64_t& seed_conflicts, std::size_t& queries) {
    constexpr std::int64_t first_stage = 64;
    const auto budget = conflict_limit > 0 ? std::min(first_stage, conflict_limit) : first_stage;
    for (const int literal : assignment) {
        solver.phase(literal);
    }
    solver.limit("conflicts", budget);
    const int status = solver.solve();
    seed_conflicts = solver.get_statistic_value("conflicts");
    if (status || (conflict_limit > 0 && seed_conflicts >= conflict_limit)) {
        return status;
    }
    for (const int literal : assignment) {
        solver.unphase(std::abs(literal));
    }
    solver.limit("conflicts", conflict_limit > 0 ? conflict_limit - seed_conflicts : -1);
    ++queries;
    return solver.solve();
}
}

SearchStats& SearchStats::operator+=(const SearchStats& other) {
    const auto sum = [](std::int64_t left, std::int64_t right) {
        return left < 0 || right < 0 ? -1 : left + right;
    };
    conflicts = sum(conflicts, other.conflicts);
    decisions = sum(decisions, other.decisions);
    propagations = sum(propagations, other.propagations);
    ticks = sum(ticks, other.ticks);
    initial_walk_ticks = std::max(initial_walk_ticks, other.initial_walk_ticks);
    walk_work += other.walk_work;
    walk_initial += other.walk_initial;
    walk_best += other.walk_best;
    seed_conflicts = sum(seed_conflicts, other.seed_conflicts);
    backend_constructions += other.backend_constructions;
    backend_queries += other.backend_queries;
    return *this;
}

void log_search_stats(std::ostream& out, const SearchStats& stats) {
    out << " conflicts=" << stats.conflicts << " decisions=" << stats.decisions
        << " propagations=" << stats.propagations << " ticks=" << stats.ticks
        << " initial_walk_ticks=" << stats.initial_walk_ticks
        << " walk_work=" << stats.walk_work << " walk_initial=" << stats.walk_initial
        << " walk_best=" << stats.walk_best << " seed_conflicts=" << stats.seed_conflicts
        << " backend_constructions=" << stats.backend_constructions << " backend_queries=" << stats.backend_queries;
}

SolveResult solve_cnf(const Cnf& original, const SolveOptions& options) {
    using parity::Mode;
    const auto start = Clock::now();
    auto native = parity::native_equations(original);
    auto variables = original.variables;
    std::vector<int> extension_clauses;
    parity::encode(native, variables, extension_clauses);
    for (const int literal : options.assumptions) {
        extension_clauses.insert(extension_clauses.end(), {literal, 0});
    }
    const auto native_end = std::ranges::remove_if(native, [](const auto& row) { return row.vars.empty(); });
    native.erase(native_end.begin(), native_end.end());

    parity::Stats stats;
    std::vector<parity::Equation> equations;
    std::vector<parity::Matrix> matrices;
    std::vector<parity::Lemma> root;
    const bool affine = options.affine != parity::AffineMode::off && !options.native &&
                        options.assumptions.empty() && original.xors.empty() &&
                        original.variables <= 32'768 && original.literals.size() <= 550'000;
    if (options.mode != Mode::off || affine) {
        equations = std::move(native);
        const auto extract_start = Clock::now();
        auto recovered = parity::extract(original, options.extract_index);
        stats.extract_us = std::chrono::duration_cast<std::chrono::microseconds>(Clock::now() - extract_start).count();
        stats.recovered = recovered.size();
        equations.insert(equations.end(), std::make_move_iterator(recovered.begin()),
                         std::make_move_iterator(recovered.end()));
    }
    if (affine) {
        auto model = parity::affine_model(original, equations, options.affine, stats);
        if (model && satisfies_cnf(original, *model)) {
            if (options.proof) {
                auto* proof = std::fopen(options.proof, "wb");
                if (!proof || std::fclose(proof)) throw std::runtime_error("could not create SAT proof placeholder");
            }
            return {10, std::move(*model), seconds(start, Clock::now()), 0, 0, 0, stats};
        }
    }
    if (options.mode != Mode::off) {
        if (options.degree_two && (!options.proof || options.hybrid_proof)) {
            stats.graph_examined = equations.size();
            const auto conflict = parity::degree_two_conflict(equations);
            if (!conflict.empty()) {
                stats.graph_conflict_rows = conflict.size();
                stats.root_clauses = 1;
                if (options.proof) {
                    std::vector<parity::Equation> origins;
                    origins.reserve(conflict.size());
                    for (const auto row : conflict) {
                        origins.push_back(std::move(equations[row]));
                    }
                    const auto base = std::ranges::count(original.literals, 0) + std::ranges::count(extension_clauses, 0);
                    XorCertificate::graph_conflict(options.proof, options.digest, options.native, options.assumptions,
                                                  base, options.binary_xor_proof, origins);
                }
                return {20, {}, seconds(start, Clock::now()), 0, 0, 0, stats};
            }
        }
        std::vector<parity::Matrix> bounded;
        const bool split = options.split_xor_root && options.mode >= Mode::root;
        matrices = parity::partition(equations, stats, split ? &bounded : nullptr);
        if (options.mode != Mode::extract) {
            std::size_t work_left = 8'000'000;
            const auto derive = [&](const std::vector<parity::Matrix>& source, bool binary) {
                for (const auto& matrix : source) {
                    const auto cost = matrix.rows.size() * matrix.vars.size();
                    if (cost > work_left) {
                        ++stats.root_skipped;
                        continue;
                    }
                    work_left -= cost;
                    auto lemmas = parity::root_lemmas(matrix, stats, binary);
                    root.insert(root.end(), std::make_move_iterator(lemmas.begin()),
                                std::make_move_iterator(lemmas.end()));
                }
            };
            derive(matrices, true);
            derive(bounded, false);
        }
        stats.root_clauses = root.size();
    }
    const auto algebra = Clock::now();
    const bool seed_phases = options.local_search == LocalSearch::four_phases;
    const bool resume_only = options.local_search == LocalSearch::four_resume;
    const bool four = options.local_search == LocalSearch::four_walk || seed_phases || resume_only;
    WalkResult walk;
    double walk_seconds = 0;
    if (four && options.mode == Mode::off && !options.native && !options.hybrid_proof && options.assumptions.empty()) {
        walk = walk_four_cnf(original, options.bounded_walk);
        walk_seconds = seconds(algebra, Clock::now());
        if (!walk.assignment.empty() && !walk.best) {
            if (options.proof) {
                auto* proof = std::fopen(options.proof, "wb");
                if (!proof || std::fclose(proof)) {
                    throw std::runtime_error("could not create SAT proof placeholder");
                }
            }
            SearchStats search;
            search.walk_work = walk.work;
            search.walk_initial = walk.initial;
            return {10, std::move(walk.assignment), seconds(start, algebra), 0,
                    seconds(algebra, Clock::now()), 0, stats, search};
        }
    }
    const auto loading = Clock::now();

    const auto close_file = [](std::FILE* file) { std::fclose(file); };
    const bool drat = options.proof && !options.hybrid_proof;
    const std::unique_ptr<std::FILE, decltype(close_file)> proof(
        drat ? std::fopen(options.proof, "wb") : nullptr, close_file);
    std::unique_ptr<parity::Propagator> propagator;
    CaDiCaL::Solver solver;
    solver.set("quiet", 1);
    if (options.local_search == LocalSearch::disabled) {
        solver.set("walk", 0);
    }
    const bool small_walk = options.local_search == LocalSearch::initial_small ||
        ((options.local_search == LocalSearch::adaptive || four) && eligible_initial_walk(original, options));
    int walk_ticks = 0;
    if (small_walk) {
        walk_ticks = 25'000;
    } else if (options.local_search == LocalSearch::initial_large) {
        walk_ticks = 250'000;
    }
    if (walk_ticks) {
        solver.set("walkmineffinit", walk_ticks);
    }
    const bool trail = parity::uses_trail(options.mode);
    if (options.disable_chronological_backtracking()) {
        // The XOR propagator follows a stack trail without retained assignments above a backjump.
        solver.set("chrono", 0);
    }
    if (drat) {
        if (!proof) {
            throw std::runtime_error("could not open DRAT proof output");
        }
        if (!options.drat_prefix.empty() &&
            std::fwrite(options.drat_prefix.data(), 1, options.drat_prefix.size(), proof.get()) !=
            options.drat_prefix.size()) {
            throw std::runtime_error("could not write preprocessing proof");
        }
        if (!solver.trace_proof(proof.get(), options.proof)) {
            throw std::runtime_error("could not open DRAT proof trace");
        }
    }
    XorCertificate* certificate = nullptr;
    if (options.proof && options.hybrid_proof) {
        const auto base = std::ranges::count(original.literals, 0) + std::ranges::count(extension_clauses, 0);
        auto tracer = std::make_unique<XorCertificate>(options.proof, options.digest, options.native,
                                                       options.assumptions, base, options.binary_xor_proof);
        certificate = tracer.get();
        solver.connect_proof_tracer(tracer.release(), true);
    }
    solver.resize(variables);
    for (const int literal : original.literals) {
        solver.add(literal);
    }
    for (const int literal : extension_clauses) {
        solver.add(literal);
    }
    if (certificate) {
        certificate->origins(equations);
    }
    for (const auto& lemma : root) {
        if (certificate) {
            certificate->expect_lemma(lemma);
        }
        add_clause(solver, lemma.clause);
    }
    if (trail && std::ranges::any_of(matrices, [](const auto& matrix) { return matrix.vars.size() > 1; })) {
        propagator = std::make_unique<parity::Propagator>(std::move(matrices), options.mode,
                                                          stats, certificate, 8'000'000, options.observe_inactive_xor);
        if (options.algebraic_branching) {
            propagator->enable_algebraic_decisions();
        }
        propagator->connect(solver);
    }

    const auto loaded = Clock::now();
    if (options.conflict_limit > 0) {
        solver.limit("conflicts", options.conflict_limit);
    }
    if (walk_ticks) {
        solver.limit("localsearch", 1);
    }
    for (const int lit : options.recovery_phases) {
        solver.phase(lit);
    }
    const bool improved = options.bounded_walk ? 2 * walk.best < walk.initial : walk.best < walk.initial;
    const bool staged = options.recovery_phases.empty() && (seed_phases || resume_only) && improved;
    const auto phases = seed_phases ? std::span<const int>(walk.assignment) : std::span<const int>{};
    std::int64_t seed_conflicts = 0;
    std::size_t queries = 1;
    const int status = staged ? solve_in_stages(solver, phases, options.conflict_limit, seed_conflicts, queries)
                              : solver.solve();
    const auto search_completed = Clock::now();
    if (certificate) {
        certificate->finish();
    }
    if (proof) {
        solver.close_proof_trace();
        if (std::fflush(proof.get()) != 0 || std::ferror(proof.get())) {
            throw std::runtime_error("failed to write DRAT proof");
        }
    }
    const auto solved = Clock::now();

    std::vector<int> model;
    if (status == 10) {
        model.reserve(original.variables);
        for (int variable = 1; variable <= original.variables; ++variable) {
            model.push_back(solver.val(variable));
        }
    }
    if (propagator) {
        solver.disconnect_external_propagator();
    }
    const auto modeled = Clock::now();
    const SearchStats search{solver.get_statistic_value("conflicts"), solver.get_statistic_value("decisions"),
                             solver.get_statistic_value("propagations"), solver.get_statistic_value("ticks"), walk_ticks,
                             walk.work, walk.initial, walk.best, seed_conflicts, 1, queries};
    if (auto* trace = options.backend_trace) {
        *trace << "c cdcl_call status=" << status << " input_variables=" << original.variables
               << " loaded_variables=" << variables
               << " input_clauses=" << std::ranges::count(original.literals, 0)
               << " native_xors=" << original.xors.size() << " assumptions=" << options.assumptions.size()
               << " irredundant=" << solver.get_statistic_value("irredundant")
               << " fixed=" << solver.get_statistic_value("fixed")
               << " eliminated=" << solver.get_statistic_value("eliminated")
               << " substituted=" << solver.get_statistic_value("substituted")
               << " active_xor=" << stats.active_initial << " inactive_xor=" << stats.inactive_initial
               << " observed_variables=" << stats.observed_variables
               << " algebra_us=" << std::chrono::duration_cast<std::chrono::microseconds>(algebra - start).count()
               << " load_us=" << std::chrono::duration_cast<std::chrono::microseconds>(loaded - loading).count()
               << " walk_us=" << std::chrono::duration_cast<std::chrono::microseconds>(loading - algebra).count()
               << " search_us=" << std::chrono::duration_cast<std::chrono::microseconds>(search_completed - loaded).count()
               << " proof_close_us=" << std::chrono::duration_cast<std::chrono::microseconds>(solved - search_completed).count()
               << " model_us=" << std::chrono::duration_cast<std::chrono::microseconds>(modeled - solved).count();
        log_search_stats(*trace, search);
        *trace << '\n';
    }
    return {status, std::move(model), seconds(start, algebra), seconds(loading, loaded),
            walk_seconds + seconds(loaded, solved), seconds(solved, modeled), stats, search,
            seconds(search_completed, solved)};
}
