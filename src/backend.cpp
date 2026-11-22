#include "backend.hpp"
#include "algebra/propagator.hpp"
#include "xor_certificate.hpp"

#include <cadical.hpp>

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <iterator>
#include <memory>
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
    if (options.mode != Mode::off) {
        equations = std::move(native);
        auto recovered = parity::extract(original);
        stats.recovered = recovered.size();
        equations.insert(equations.end(), std::make_move_iterator(recovered.begin()),
                         std::make_move_iterator(recovered.end()));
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
        (options.local_search == LocalSearch::adaptive && eligible_initial_walk(original, options));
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
    if (drat && (!proof || !solver.trace_proof(proof.get(), options.proof))) {
        throw std::runtime_error("could not open DRAT proof output");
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
                                                          stats, certificate);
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
    const int status = solver.solve();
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
    SearchStats search;
    if (options.local_search) {
        search = {solver.get_statistic_value("conflicts"), solver.get_statistic_value("decisions"),
                  solver.get_statistic_value("propagations"), solver.get_statistic_value("ticks"), walk_ticks};
    }
    return {status, std::move(model), seconds(start, algebra), seconds(algebra, loaded),
            seconds(loaded, solved), seconds(solved, Clock::now()), stats, search,
            seconds(search_completed, solved)};
}
