#include "algebra/propagator.hpp"
#include "xor_certificate.hpp"

#include <algorithm>
#include <cstdlib>
#include <stdexcept>

namespace parity {

Propagator::Propagator(std::vector<Matrix> matrices, bool incremental, Stats& stats,
                       XorCertificate* certificate, std::size_t work_budget)
    : incremental_(incremental), stats_(stats), certificate_(certificate), work_left_(work_budget) {
    for (auto& matrix : matrices) {
        // Singletons are already ordinary units and never need a callback.
        if (matrix.vars.size() < 2) {
            continue;
        }
        const auto component = states_.size();
        for (std::size_t col = 0; col < matrix.vars.size(); ++col) {
            locations_.emplace(matrix.vars[col], Location{component, col});
        }
        const auto columns = matrix.vars.size();
        auto projection = incremental ? matrix.rows : std::vector<Row>{};
        states_.push_back({std::move(matrix), std::move(projection), std::vector<std::int8_t>(columns)});
        dirty_.insert(component);
    }
}

void Propagator::connect(CaDiCaL::Solver& solver) {
    solver.connect_external_propagator(this);
    for (const auto& [var, _] : locations_) {
        solver.add_observed_var(var);
    }
}

void Propagator::update(int literal, bool undo) {
    const auto [component, column] = locations_.at(std::abs(literal));
    auto& state = states_[component];
    state.values[column] = undo ? 0 : (literal > 0 ? 1 : -1);
    if (!state.disabled) {
        if (incremental_) {
            substitute(state.projected, state.matrix.rows, column, literal > 0);
        }
        dirty_.insert(component);
    }
}

void Propagator::notify_assignment(const std::vector<int>& literals) {
    for (const int literal : literals) {
        const auto [component, column] = locations_.at(std::abs(literal));
        const auto current = states_[component].values[column];
        if (current == (literal > 0 ? 1 : -1)) {
            continue;
        }
        if (current) {
            throw std::runtime_error("CaDiCaL changed an observed assignment without backtracking");
        }
        update(literal, false);
        trail_.push_back(literal);
    }
}

void Propagator::notify_new_decision_level() {
    levels_.push_back(trail_.size());
}

void Propagator::notify_backtrack(std::size_t level) {
    ++stats_.backtracks;
    conflict_.reset();
    const auto keep = levels_.at(level);
    while (trail_.size() > keep) {
        const auto literal = trail_.back();
        update(literal, true);
        reasons_.erase(literal);
        trail_.pop_back();
    }
    levels_.resize(level);
}

Reduction Propagator::current(const State& state) const {
    if (incremental_) {
        return reduce(state.projected, state.matrix.vars.size());
    }
    auto projected = state.matrix.rows;
    for (std::size_t col = 0; col < state.values.size(); ++col) {
        if (state.values[col]) {
            substitute(projected, state.matrix.rows, col, state.values[col] > 0);
        }
    }
    return reduce(projected, state.matrix.vars.size());
}

int Propagator::cb_propagate() {
    if (conflict_) {
        return 0;
    }
    while (!dirty_.empty()) {
        const auto component = *dirty_.begin();
        dirty_.erase(dirty_.begin());
        auto& state = states_[component];
        const auto cost = state.matrix.rows.size() * state.matrix.vars.size();
        if (cost > work_left_) {
            state.disabled = true;
            ++stats_.disabled;
            continue;
        }
        work_left_ -= cost;
        ++stats_.rebuilds;
        const auto reduced = current(state);
        if (reduced.inconsistent) {
            const auto first = reduced.rows.begin() + reduced.rank;
            const auto bad = std::ranges::find_if(first, reduced.rows.end(), &Row::rhs);
            conflict_ = Reason{explain(state.matrix, *bad, state.values)};
            return 0;
        }
        for (const auto& row : reduced.rows) {
            if (weight(row.variables) != 1) {
                continue;
            }
            for (std::size_t col = 0; col < state.values.size(); ++col) {
                if (bit(row.variables, col)) {
                    const int var = state.matrix.vars[col];
                    const int literal = row.rhs ? var : -var;
                    reasons_.insert_or_assign(literal, Reason{explain(state.matrix, row, state.values)});
                    ++stats_.propagations;
                    return literal;
                }
            }
        }
    }
    return 0;
}

int Propagator::cb_add_reason_clause_lit(int literal) {
    auto& reason = reasons_.at(literal);
    if (reason.cursor < reason.lemma.clause.size()) {
        return reason.lemma.clause[reason.cursor++];
    }
    reason.cursor = 0;
    if (certificate_) {
        certificate_->expect_lemma(reason.lemma);
    }
    ++stats_.reasons;
    return 0;
}

bool Propagator::cb_has_external_clause(bool& forgettable) {
    forgettable = false;
    return conflict_.has_value();
}

int Propagator::cb_add_external_clause_lit() {
    auto& reason = conflict_.value();
    if (reason.cursor < reason.lemma.clause.size()) {
        return reason.lemma.clause[reason.cursor++];
    }
    if (certificate_) {
        certificate_->expect_lemma(reason.lemma);
    }
    conflict_.reset();
    ++stats_.conflicts;
    return 0;
}

bool Propagator::cb_check_found_model(const std::vector<int>& model) {
    if (conflict_) {
        return false;
    }
    std::map<int, bool> values;
    for (const int literal : model) {
        values.emplace(std::abs(literal), literal > 0);
    }
    for (const auto& state : states_) {
        std::vector<std::int8_t> assignment;
        for (const int var : state.matrix.vars) {
            assignment.push_back(values.at(var) ? 1 : -1);
        }
        for (const auto& row : state.matrix.rows) {
            bool rhs = row.rhs;
            for (std::size_t col = 0; col < assignment.size(); ++col) {
                rhs ^= bit(row.variables, col) && assignment[col] > 0;
            }
            if (rhs) {
                conflict_ = Reason{explain(state.matrix, row, assignment)};
                return false;
            }
        }
    }
    return true;
}
}  // namespace parity
