#include "backend.hpp"
#include "algebra/propagator.hpp"
#include "walk.hpp"
#include "xor_certificate.hpp"

#include <cadical.hpp>

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <fstream>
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

SearchStats snapshot(const CaDiCaL::Solver& solver) {
    return {solver.get_statistic_value("conflicts"), solver.get_statistic_value("decisions"),
            solver.get_statistic_value("propagations"), solver.get_statistic_value("ticks")};
}

std::vector<int> full_model(CaDiCaL::Solver& solver, int variables) {
    std::vector<int> model;
    model.reserve(variables);
    for (int variable = 1; variable <= variables; ++variable) {
        model.push_back(solver.val(variable));
    }
    return model;
}

std::int64_t microseconds(Clock::duration duration) {
    return std::chrono::duration_cast<std::chrono::microseconds>(duration).count();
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

void native_affine_proof(const SolveOptions& options, std::span<const std::size_t> origins) {
    if (options.digest.empty()) throw std::logic_error("affine certificate requires an original input digest");
    std::ofstream out(options.proof, std::ios::binary);
    out.exceptions(std::ios::badbit | std::ios::failbit);
    out << "hybrid-affine 1 " << options.digest << "\nassumptions " << options.assumptions.size();
    for (const int lit : options.assumptions) out << ' ' << lit;
    out << "\norigins " << origins.size();
    for (const auto index : origins) out << ' ' << index;
    out << '\n';
    out.close();
}

std::optional<SolveResult> decide_affine(const Cnf& original, const SolveOptions& options,
                                       std::span<const parity::Equation> native, parity::Stats& stats,
                                       Clock::time_point start) {
    using parity::AffineStop;
    const auto fallback = [&](AffineStop reason) {
        stats.affine_stop = reason;
        return std::nullopt;
    };
    if (original.variables > 32'768 || original.literals.size() > 550'000 ||
        options.assumptions.size() > 1024 || (!options.native && !original.xors.empty())) {
        return fallback(AffineStop::unsupported);
    }
    std::vector<parity::Equation> source;
    std::size_t clauses = 0;
    if (options.native) {
        std::size_t occurrences = original.literals.size();
        for (const auto& row : original.xors) occurrences += 1 + row.size();
        if (occurrences > 550'000) return fallback(AffineStop::unsupported);
        source.assign(native.begin(), native.end());
        for (std::size_t i = 0; i < original.literals.size(); i += 2) {
            if (!original.literals[i] || i + 1 >= original.literals.size() || original.literals[i + 1]) {
                return fallback(AffineStop::uncovered);
            }
            const int literal = original.literals[i];
            source.push_back({{std::abs(literal)}, literal > 0, {}});
            ++clauses;
        }
        for (const auto& row : source) {
            stats.affine_units += row.vars.size() == 1;
            stats.affine_rows += row.vars.size() > 1;
        }
    } else {
        const auto extracting = Clock::now();
        source = parity::extract(original, options.extract_index);
        stats.extract_us = microseconds(Clock::now() - extracting);
        if (!parity::affine_covers(original, source, stats)) return fallback(AffineStop::uncovered);
        clauses = std::ranges::count(original.literals, 0);
    }
    const auto base_rows = source.size();
    for (std::size_t i = 0; i < options.assumptions.size(); ++i) {
        const int lit = options.assumptions[i];
        auto& row = source.emplace_back(parity::Equation{{std::abs(lit)}, lit > 0, {}});
        if (!options.native) row.clauses.push_back(clauses + i + 1);
    }
    parity::AffineDecision proof;
    if (auto* cache = options.affine_cache; cache && options.native) {
        const auto base = std::span(source).first(base_rows);
        const bool reused = cache->session && cache->variables == original.variables &&
            std::ranges::equal(cache->ordered_rows, base, [](const auto& left, const auto& right) {
                return left.vars == right.vars && left.rhs == right.rhs;
            });
        if (!reused) {
            *cache = {original.variables, {base.begin(), base.end()},
                      std::make_unique<parity::AffineSession>(original.variables, base, true)};
        }
        proof = cache->session->query(std::span(source).subspan(base_rows), reused, stats);
    } else {
        proof = parity::affine_decide(original.variables, source, options.affine, stats,
                                      options.proof && options.affine_certificate);
    }
    if (!proof.status) return fallback(proof.stop);
    if (proof.status == 20 && options.proof && !options.affine_certificate) return fallback(AffineStop::certificate);
    const auto decided = Clock::now();
    if (proof.status == 20 && options.proof) {
        if (options.native) {
            native_affine_proof(options, proof.origins);
        } else {
            std::vector<parity::Equation> selected;
            selected.reserve(proof.origins.size());
            for (const auto id : proof.origins) selected.push_back(std::move(source[id - 1]));
            XorCertificate::graph_conflict(options.proof, options.digest, false, options.assumptions,
                clauses + options.assumptions.size(), options.binary_xor_proof, selected);
        }
    }
    if (proof.status == 10) {
        const auto holds = [&](const parity::Equation& row) {
            bool rhs = false;
            for (const int v : row.vars) rhs ^= proof.model[v - 1] > 0;
            return rhs == row.rhs;
        };
        if (!satisfies_cnf(original, proof.model) || !std::ranges::all_of(source, holds)) {
            throw std::logic_error("affine model violates the original query");
        }
        stats.affine_nullity = original.variables - stats.affine_rank;
        if (options.proof) {
            std::ofstream out(options.proof, std::ios::binary);
            out.exceptions(std::ios::badbit | std::ios::failbit);
            out.close();
        }
    }
    stats.affine_status = proof.status;
    return SolveResult{proof.status, std::move(proof.model), seconds(start, decided), 0,
                       seconds(decided, Clock::now()), 0, stats};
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
    parity::Stats stats;
    if (options.affine_decision) {
        if (auto result = decide_affine(original, options, native, stats, start)) {
            return std::move(*result);
        }
    }
    auto variables = original.variables;
    std::vector<int> extension_clauses;
    parity::encode(native, variables, extension_clauses);
    for (const int literal : options.assumptions) {
        extension_clauses.insert(extension_clauses.end(), {literal, 0});
    }
    const auto native_end = std::ranges::remove_if(native, [](const auto& row) { return row.vars.empty(); });
    native.erase(native_end.begin(), native_end.end());

    std::vector<parity::Equation> equations;
    std::vector<parity::Matrix> matrices;
    std::vector<parity::Lemma> root;
    const bool affine = !options.affine_decision && options.affine != parity::AffineMode::off && !options.native &&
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
                                                          stats, certificate, 8'000'000, options.xor_observation,
                                                          options.xor_component_trace != nullptr);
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

    auto model = status == 10 ? full_model(solver, original.variables) : std::vector<int>{};
    if (propagator) {
        solver.disconnect_external_propagator();
        if (options.xor_component_trace) propagator->log_components(*options.xor_component_trace);
    }
    const auto modeled = Clock::now();
    auto search = snapshot(solver);
    search.initial_walk_ticks = walk_ticks;
    search.walk_work = walk.work;
    search.walk_initial = walk.initial;
    search.walk_best = walk.best;
    search.seed_conflicts = seed_conflicts;
    search.backend_constructions = 1;
    search.backend_queries = queries;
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
               << " algebra_us=" << microseconds(algebra - start)
               << " load_us=" << microseconds(loaded - loading)
               << " walk_us=" << microseconds(loading - algebra)
               << " search_us=" << microseconds(search_completed - loaded)
               << " proof_close_us=" << microseconds(solved - search_completed)
               << " model_us=" << microseconds(modeled - solved);
        log_search_stats(*trace, search);
        *trace << '\n';
    }
    return {status, std::move(model), seconds(start, algebra), seconds(loading, loaded),
            walk_seconds + seconds(loaded, solved), seconds(solved, modeled), stats, search,
            seconds(search_completed, solved)};
}

struct PlainCnfSession::State {
    State(int variables, std::span<const int> scope, bool disable_chrono, bool disable_walk, std::ostream* trace)
        : variables(variables), base(scope.begin(), scope.end()), trace(trace) {
        solver.set("quiet", 1);
        if (disable_chrono) solver.set("chrono", 0);
        if (disable_walk) solver.set("walk", 0);
        solver.resize(variables);
    }

    void validate(std::span<const int> literals, bool allow_zero) const {
        for (const int lit : literals) {
            if (lit < -variables || lit > variables || (!lit && !allow_zero)) {
                throw std::invalid_argument("literal outside the fixed session variable universe");
            }
        }
    }

    CaDiCaL::Solver solver;
    int variables;
    std::vector<int> base;
    std::ostream* trace;
    SearchStats previous;
    std::size_t clauses = 0, added = 0;
    bool first = true;
    Clock::duration loading{};
};

PlainCnfSession::PlainCnfSession(int variables, std::span<const int> base_assumptions,
                                 bool disable_chrono, bool disable_walk, std::ostream* trace) {
    if (variables < 0) throw std::invalid_argument("negative session variable count");
    const auto start = Clock::now();
    state_ = std::make_unique<State>(variables, base_assumptions, disable_chrono, disable_walk, trace);
    state_->validate(base_assumptions, false);
    state_->loading = Clock::now() - start;
}

PlainCnfSession::~PlainCnfSession() = default;

void PlainCnfSession::add_clauses(std::span<const int> clauses) {
    if (clauses.empty()) return;
    if (clauses.back()) throw std::invalid_argument("unterminated session clause");
    const auto start = Clock::now();
    auto& state = *state_;
    state.validate(clauses, true);
    for (const int lit : clauses) {
        state.solver.add(lit);
        state.added += lit == 0;
    }
    state.loading += Clock::now() - start;
}

SolveResult PlainCnfSession::query(std::span<const int> assumptions, std::int64_t conflict_limit,
                                   std::vector<int>* failed_assumptions) {
    auto& state = *state_;
    auto& solver = state.solver;
    state.validate(assumptions, false);
    const auto start = Clock::now();
    for (const int lit : state.base) solver.assume(lit);
    for (const int lit : assumptions) solver.assume(lit);
    solver.limit("conflicts", conflict_limit > 0 ? conflict_limit : -1);
    const auto ready = Clock::now();
    const int status = solver.solve();
    const auto solved = Clock::now();
    auto model = status == 10 ? full_model(solver, state.variables) : std::vector<int>{};
    if (failed_assumptions) {
        std::vector<int> failed;
        if (status == 20) {
            for (const auto scope : {std::span<const int>(state.base), assumptions}) {
                for (const int lit : scope) {
                    if (solver.failed(lit)) failed.push_back(lit);
                }
            }
        }
        *failed_assumptions = std::move(failed);
    }
    const auto modeled = Clock::now();
    const auto current = snapshot(solver);
    const auto delta = [](std::int64_t value, std::int64_t prior) {
        return value < 0 || prior < 0 ? -1 : value - prior;
    };
    SearchStats work{delta(current.conflicts, state.previous.conflicts),
                     delta(current.decisions, state.previous.decisions),
                     delta(current.propagations, state.previous.propagations),
                     delta(current.ticks, state.previous.ticks)};
    work.backend_constructions = state.first;
    work.backend_queries = 1;
    state.clauses += state.added;
    const auto loading = state.loading + (ready - start);
    if (state.trace) {
        auto& out = *state.trace;
        out << "c cdcl_call status=" << status << " input_variables=" << state.variables
            << " loaded_variables=" << state.variables << " input_clauses=" << state.clauses
            << " native_xors=0 assumptions=" << state.base.size() + assumptions.size()
            << " irredundant=" << solver.get_statistic_value("irredundant")
            << " fixed=" << solver.get_statistic_value("fixed")
            << " eliminated=" << solver.get_statistic_value("eliminated")
            << " substituted=" << solver.get_statistic_value("substituted")
            << " active_xor=0 inactive_xor=0 observed_variables=0 session=1 added_clauses=" << state.added
            << " algebra_us=0 load_us=" << microseconds(loading) << " walk_us=0"
            << " search_us=" << microseconds(solved - ready) << " proof_close_us=0"
            << " model_us=" << microseconds(modeled - solved);
        log_search_stats(out, work);
        out << '\n';
    }
    state.previous = current;
    state.first = false;
    state.added = 0;
    state.loading = Clock::duration::zero();
    return {status, std::move(model), 0, std::chrono::duration<double>(loading).count(),
            seconds(ready, solved), seconds(solved, modeled), {}, work};
}
