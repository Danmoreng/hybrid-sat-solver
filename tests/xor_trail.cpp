#include "algebra/propagator.hpp"

#include <algorithm>
#include <cstdlib>
#include <iostream>
#include <random>
#include <stdexcept>

using namespace parity;

namespace {
void require(bool condition, const char* message) {
    if (!condition) {
        throw std::runtime_error(message);
    }
}

bool value(int literal, unsigned assignment) {
    return bool((assignment >> (std::abs(literal) - 1)) & 1U) == (literal > 0);
}

bool satisfies(const std::vector<int>& clause, unsigned assignment) {
    return std::ranges::any_of(clause, [assignment](int lit) { return value(lit, assignment); });
}

bool satisfies(const Equation& equation, unsigned assignment) {
    bool parity = false;
    for (int var : equation.vars) {
        parity ^= value(var, assignment);
    }
    return parity == equation.rhs;
}

void load(CaDiCaL::Solver& solver, int variables, const std::vector<int>& literals) {
    solver.set("quiet", 1);
    solver.set("chrono", 0);
    solver.resize(variables);
    for (int lit : literals) {
        solver.add(lit);
    }
}

void check_lemma(const std::vector<Equation>& rows, const std::vector<int>& clause) {
    for (unsigned assignment = 0; assignment < 32; ++assignment) {
        require(satisfies(clause, assignment) || !std::ranges::all_of(rows, [assignment](const auto& row) {
            return satisfies(row, assignment);
        }), "clause is not entailed by the unprojected equations");
    }
}

void trace(Mode mode) {
    const std::vector<Equation> rows{{{1, 2, 3}, true, {}}, {{2, 3, 4, 5}, true, {}}};
    Stats stats;
    Propagator actor(partition(rows, stats), mode, stats);
    actor.notify_new_decision_level();
    actor.notify_assignment({1});
    actor.notify_new_decision_level();
    actor.notify_assignment({4});
    require(actor.cb_propagate() == -5, "missed conditional implication");
    std::vector<int> reason;
    for (int lit; (lit = actor.cb_add_reason_clause_lit(-5));) {
        reason.push_back(lit);
    }
    check_lemma(rows, reason);
    actor.notify_assignment({-5});
    actor.notify_backtrack(1);
    actor.notify_new_decision_level();
    actor.notify_assignment({-4});
    require(actor.cb_propagate() == 5, "stale projection after undo");
    actor.notify_backtrack(1);
    actor.notify_new_decision_level();
    actor.notify_assignment({4, 5});
    require(actor.cb_propagate() == 0, "a contradiction is not a propagation");
    bool forgettable = true;
    require(actor.cb_has_external_clause(forgettable) && !forgettable, "missing conflict clause");
    std::vector<int> clause;
    for (int lit; (lit = actor.cb_add_external_clause_lit());) {
        clause.push_back(lit);
    }
    check_lemma(rows, clause);
    require(!actor.cb_has_external_clause(forgettable), "replayed already consumed conflict");
    require(!actor.cb_check_found_model({1, 2, -3, 4, 5}), "invalid model accepted");
    require(actor.cb_has_external_clause(forgettable), "missing model rejection explanation");
    Propagator exhausted(partition(rows, stats), mode, stats, nullptr, 0);
    exhausted.notify_assignment({1, 4});
    require(exhausted.cb_propagate() == 0 && stats.disabled == 1, "budget did not disable algebra");
}

void differential() {
    std::mt19937 random(319730);
    std::size_t queries = 0, backtracks = 0;
    for (int trial = 0; trial < 50; ++trial) {
        const int variables = 9;
        std::vector<Equation> rows;
        for (int index = 0; index < 4; ++index) {
            std::vector<int> literals;
            while (literals.size() < 4) {
                const int var = 1 + random() % variables;
                if (std::ranges::none_of(literals, [var](int lit) { return std::abs(lit) == var; })) {
                    literals.push_back(random() & 1 ? var : -var);
                }
            }
            rows.push_back(normalize(literals));
        }
        auto maximum = variables;
        std::vector<int> input;
        encode(rows, maximum, input);
        std::vector<std::vector<int>> clauses;
        for (int index = 0; index < 4; ++index) {
            std::vector<int> clause;
            for (int position = 0; position < 3; ++position) {
                const int var = 1 + random() % variables;
                clause.push_back(random() & 1 ? var : -var);
            }
            input.insert(input.end(), clause.begin(), clause.end());
            input.push_back(0);
            clauses.push_back(std::move(clause));
        }
        Stats stats[3];
        Propagator rebuild(partition(rows, stats[0]), Mode::rebuild, stats[0]);
        Propagator incremental(partition(rows, stats[1]), Mode::trail, stats[1]);
        Propagator pivot(partition(rows, stats[2]), Mode::pivot, stats[2]);
        CaDiCaL::Solver off, fresh, cached, updated;
        std::array solvers{&off, &fresh, &cached, &updated};
        for (auto* solver : solvers) {
            load(*solver, maximum, input);
        }
        rebuild.connect(fresh);
        incremental.connect(cached);
        pivot.connect(updated);
        for (int query = 0; query < 24; ++query) {
            std::vector<int> assumptions;
            for (unsigned index = 0, count = random() % 6; index < count; ++index) {
                const int var = 1 + random() % variables;
                assumptions.push_back(random() & 1 ? var : -var);
            }
            if (query == 12) {
                clauses.push_back({-1, 9});
                for (auto* solver : solvers) {
                    solver->add(-1);
                    solver->add(9);
                    solver->add(0);
                }
            }
            const auto valid = [&](unsigned assignment) {
                return std::ranges::all_of(rows, [assignment](const auto& row) { return satisfies(row, assignment); }) &&
                       std::ranges::all_of(clauses, [assignment](const auto& clause) { return satisfies(clause, assignment); }) &&
                       std::ranges::all_of(assumptions, [assignment](int lit) { return value(lit, assignment); });
            };
            bool sat = false;
            for (unsigned assignment = 0; !sat && assignment < (1U << variables); ++assignment) {
                sat = valid(assignment);
            }
            for (auto* solver : solvers) {
                for (const int lit : assumptions) {
                    solver->assume(lit);
                }
                require(solver->solve() == (sat ? 10 : 20), "incremental status mismatch");
                if (sat) {
                    unsigned assignment = 0;
                    for (int var = 1; var <= variables; ++var) {
                        assignment |= unsigned(solver->val(var) > 0) << (var - 1);
                    }
                    require(valid(assignment), "incremental witness failure");
                }
            }
            ++queries;
        }
        require(stats[0].propagations == stats[1].propagations &&
                stats[0].conflicts == stats[1].conflicts, "projection modes diverged");
        backtracks += stats[1].backtracks;
        fresh.disconnect_external_propagator();
        cached.disconnect_external_propagator();
        updated.disconnect_external_propagator();
    }
    require(backtracks > 0, "expected to test at least one actual backtrack");
    std::cout << queries << " scoped incremental queries and " << backtracks << " actual backtracks passed\n";
}

void inactive_observation() {
    const std::vector<Equation> rows{{{1, 2, 3}, true, {}}, {{4, 5, 6}, true, {}}};
    Cnf original;
    original.variables = 6;
    auto variables = original.variables;
    parity::encode(rows, variables, original.literals);
    for (const bool observe_inactive : {false, true}) {
        Stats stats;
        Propagator actor(partition(rows, stats), Mode::pivot, stats, nullptr, 3, observe_inactive ? Observation::all : Observation::active);
        CaDiCaL::Solver solver;
        load(solver, variables, original.literals);
        actor.connect(solver);
        require(stats.active_initial == 1 && stats.inactive_initial == 1, "expected one inactive matrix");
        require(stats.observed_variables == (observe_inactive ? 6U : 3U), "incorrect observation set");
        require(solver.solve() == 10, "encoded matrices should be satisfiable");
        for (const auto& row : rows) {
            bool rhs = false;
            for (int var : row.vars) rhs ^= solver.val(var) > 0;
            require(rhs == row.rhs, "omitted matrix must still be enforced");
        }
        for (int literal : {-4, -5, -6}) solver.assume(literal);
        require(solver.solve() == 20, "omitted matrix admitted a contradictory assumption query");
        solver.disconnect_external_propagator();
    }
}

void algebraic_decisions() {
    const std::vector<Equation> rows{{{1, 2, 3}, true, {}}, {{2, 4, 5}, false, {}}};
    Stats stats;
    Propagator actor(partition(rows, stats), Mode::pivot, stats);
    require(actor.cb_decide() == 0, "inactive decision policy proposed a literal");
    actor.enable_algebraic_decisions();
    require(actor.cb_decide() == 2, "missed variable shared by two XOR rows");
    actor.notify_new_decision_level();
    actor.notify_assignment({1, 2});
    require(actor.cb_decide() == 4, "decision policy suggested an assigned variable");
    actor.notify_backtrack(0);
    require(actor.cb_decide() == 2, "decision scores failed to follow trail undo");
    for (int i = 0; i < 40; ++i) {
        actor.cb_decide();
    }
    require(stats.decision_suggestions == 32 && actor.cb_decide() == 0, "decision allowance was exceeded");
}
}

int main() {
    trace(Mode::rebuild);
    trace(Mode::trail);
    trace(Mode::pivot);
    differential();
    algebraic_decisions();
    inactive_observation();
}
