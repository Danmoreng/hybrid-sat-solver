#include "algebra/propagator.hpp"
#include "xor_certificate.hpp"

#include <algorithm>
#include <chrono>
#include <cstdlib>
#include <numeric>
#include <ostream>
#include <stdexcept>

namespace parity {
namespace {
std::size_t terms(std::span<const Row> rows) {
    return std::accumulate(rows.begin(), rows.end(), std::size_t{0}, [](std::size_t sum, const Row& row) {
        return sum + weight(row.variables);
    });
}

class Measurement {
public:
    explicit Measurement(std::size_t* total)
        : total_(total), begin_(total ? Clock::now() : Clock::time_point{}) {}
    ~Measurement() {
        if (total_) *total_ += std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now() - begin_).count();
    }
private:
    using Clock = std::chrono::steady_clock;
    std::size_t* total_;
    Clock::time_point begin_;
};
}

Propagator::Propagator(std::vector<Matrix> matrices, Mode mode, Stats& stats,
                       XorCertificate* certificate, std::size_t work_budget, Observation observation, bool diagnostics)
    : mode_(mode), stats_(stats), certificate_(certificate), work_left_(work_budget) {
    for (auto& matrix : matrices) {
        // Singletons are already ordinary units and never need a callback.
        if (matrix.vars.size() < 2) {
            continue;
        }
        const auto component = states_.size();
        const auto columns = matrix.vars.size();
        const auto diagnostic_index = diagnostics_.size();
        auto* metrics = diagnostics ? &diagnostics_.emplace_back(columns, matrix.rows.size(), terms(matrix.rows)) : nullptr;
        // Each binary parity relation is already propagation-complete in its source clauses.
        if (observation == Observation::gated && std::ranges::all_of(matrix.rows, [](const Row& row) {
                return weight(row.variables) <= 2;
            })) {
            ++stats_.gated_initial;
            if (metrics) metrics->gated = true;
            continue;
        }
        auto projection = mode_ == Mode::trail ? matrix.rows : std::vector<Row>{};
        auto& state = states_.emplace_back(std::move(matrix), std::move(projection),
                                           std::vector<std::int8_t>(columns), std::nullopt, false, diagnostic_index);
        if (mode_ >= Mode::pivot && charge(state, state.matrix.rows.size() * columns)) {
            const auto lookup = mode_ == Mode::pivot_sparse ? PivotLookup::indexed
                              : mode_ == Mode::pivot_auto ? PivotLookup::adaptive : PivotLookup::scan;
            state.pivots.emplace(state.matrix.rows, columns, lookup);
            ++stats_.pivot_bases;
            stats_.pivot_index_builds += state.pivots->indexed();
        }
        if (state.disabled) {
            ++stats_.inactive_initial;
            if (observation != Observation::all) {
                // These equations are already enforced by the loaded clauses. Without callbacks,
                // keep this component out of the model checker as well as the observation set.
                states_.pop_back();
                continue;
            }
        } else {
            dirty_.insert(component);
            ++stats_.active_initial;
        }
        if (metrics) {
            metrics->enabled = !state.disabled;
            metrics->observed = columns;
            if (state.pivots) metrics->basis_terms_peak = terms(state.pivots->rows());
        }
        for (std::size_t column = 0; column < columns; ++column) {
            locations_.emplace(state.matrix.vars[column], Location{component, column});
        }
    }
}

void Propagator::log_components(std::ostream& out) const {
    for (std::size_t index = 0; index < diagnostics_.size(); ++index) {
        const auto& work = diagnostics_[index];
        out << "c xor_component id=" << index << " variables=" << work.variables << " rows=" << work.rows
            << " input_terms=" << work.input_terms << " basis_terms_peak=" << work.basis_terms_peak
            << " observed=" << work.observed << " enabled=" << work.enabled << " gated=" << work.gated
            << " implications=" << work.implications << " conflicts=" << work.conflicts
            << " update_ns=" << work.update_ns << " undo_ns=" << work.undo_ns
            << " explanation_ns=" << work.explanation_ns << '\n';
    }
}

Propagator::ComponentStats* Propagator::diagnostic(const State& state) {
    return diagnostics_.empty() ? nullptr : &diagnostics_[state.diagnostic_index];
}

Propagator::Reason Propagator::reason_for(const State& state, const Row& row,
                                          std::span<const std::int8_t> values, bool conflict) {
    auto* work = diagnostic(state);
    if (work) {
        work->conflicts += conflict;
        work->implications += !conflict;
    }
    const Measurement time(work ? &work->explanation_ns : nullptr);
    return Reason{explain(state.matrix, row, values)};
}

void Propagator::connect(CaDiCaL::Solver& solver) {
    solver.connect_external_propagator(this);
    stats_.observed_variables = locations_.size();
    for (const auto& [var, _] : locations_) {
        solver.add_observed_var(var);
    }
}

void Propagator::enable_algebraic_decisions() {
    std::size_t inspected = 0;
    for (std::size_t component = 0; component < states_.size() && decision_rows_.size() < 64; ++component) {
        const auto& state = states_[component];
        if (state.disabled) {
            continue;
        }
        for (const auto& row : state.matrix.rows) {
            if (++inspected > 512) {
                return;
            }
            const auto width = weight(row.variables);
            if (width < 2 || width > 12) {
                continue;
            }
            auto& entry = decision_rows_.emplace_back(component, std::vector<std::size_t>{});
            entry.columns.reserve(width);
            for (std::size_t col = 0; col < state.values.size(); ++col) {
                if (bit(row.variables, col)) {
                    entry.columns.push_back(col);
                }
            }
            if (decision_rows_.size() == 64) {
                break;
            }
        }
    }
}

int Propagator::cb_decide() {
    if (decision_rows_.empty() || decision_rounds_ >= 128 || stats_.decision_suggestions >= 32) {
        return 0;
    }
    ++decision_rounds_;
    std::map<int, unsigned> scores;
    for (const auto& row : decision_rows_) {
        const auto& state = states_[row.component];
        if (state.disabled) {
            continue;
        }
        ++stats_.decision_row_scans;
        std::array<int, 4> free{};
        std::size_t count = 0;
        for (const auto col : row.columns) {
            if (!state.values[col]) {
                free[count++] = state.matrix.vars[col];
                if (count == free.size()) {
                    break;
                }
            }
        }
        if (count == 2 || count == 3) {
            const unsigned benefit = count == 2 ? 8 : 1;
            for (std::size_t i = 0; i < count; ++i) {
                scores[free[i]] += benefit;
            }
        }
    }
    const auto best = std::ranges::max_element(scores, {}, &std::pair<const int, unsigned>::second);
    if (best == scores.end()) {
        return 0;
    }
    ++stats_.decision_suggestions;
    return best->first;
}

void Propagator::update(int literal, bool undo) {
    const auto [component, column] = locations_.at(std::abs(literal));
    auto& state = states_[component];
    auto* work = diagnostic(state);
    const Measurement time(work ? (undo ? &work->undo_ns : &work->update_ns) : nullptr);
    state.values[column] = undo ? 0 : (literal > 0 ? 1 : -1);
    if (state.disabled) {
        return;
    }
    if (state.pivots) {
        if (!charge(state, state.matrix.rows.size() * Bits{}.size())) {
            return;
        }
        const bool was_indexed = state.pivots->indexed();
        if (undo) {
            state.pivots->undo(column);
            ++stats_.pivot_undos;
        } else {
            state.pivots->assign(column, literal > 0);
            ++stats_.pivot_assigns;
        }
        stats_.pivot_index_updates += was_indexed;
        stats_.pivot_index_builds += !was_indexed && state.pivots->indexed();
        stats_.pivot_index_drops += was_indexed && !state.pivots->indexed();
    } else if (mode_ == Mode::trail) {
        substitute(state.projected, state.matrix.rows, column, literal > 0);
    }
    dirty_.insert(component);
}

bool Propagator::charge(State& state, std::size_t cost) {
    if (cost > work_left_) {
        state.disabled = true;
        ++stats_.disabled;
        return false;
    }
    work_left_ -= cost;
    return true;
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
    if (mode_ == Mode::trail) {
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
        const auto columns = state.matrix.vars.size();
        const auto cost = state.matrix.rows.size() * (state.pivots ? Bits{}.size() : columns);
        if (state.disabled || !charge(state, cost)) {
            continue;
        }
        Reduction reduced{};
        const Row* bad = nullptr;
        const Row* unit = nullptr;
        if (state.pivots) {
            ++stats_.pivot_scans;
            bad = state.pivots->conflict();
            if (!bad) {
                unit = state.pivots->unit();
            }
        } else {
            ++stats_.rebuilds;
            reduced = current(state);
            if (reduced.inconsistent) {
                const auto first = reduced.rows.begin() + reduced.rank;
                bad = &*std::ranges::find_if(first, reduced.rows.end(), &Row::rhs);
            } else {
                const auto found = std::ranges::find_if(reduced.rows, [](const Row& row) {
                    return weight(row.variables) == 1;
                });
                if (found != reduced.rows.end()) {
                    unit = &*found;
                }
            }
        }
        if (auto* work = diagnostic(state)) {
            work->basis_terms_peak = std::max(work->basis_terms_peak, terms(state.pivots ? state.pivots->rows() : reduced.rows));
        }
        if (bad) {
            conflict_ = reason_for(state, *bad, state.values, true);
            return 0;
        }
        if (unit) {
            std::size_t col = 0;
            while (!bit(unit->variables, col)) {
                ++col;
            }
            const int var = state.matrix.vars[col];
            const int literal = unit->rhs ? var : -var;
            reasons_.insert_or_assign(literal, reason_for(state, *unit, state.values, false));
            ++stats_.propagations;
            return literal;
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
    if (states_.empty()) return true;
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
                conflict_ = reason_for(state, row, assignment, true);
                return false;
            }
        }
    }
    return true;
}
}  // namespace parity
