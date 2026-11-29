#pragma once

#include "algebra/pivot.hpp"

#include <cadical.hpp>

#include <map>
#include <optional>
#include <set>

class XorCertificate;

namespace parity {

class Propagator final : public CaDiCaL::ExternalPropagator {
public:
    Propagator(std::vector<Matrix> matrices, Mode mode, Stats& stats,
               XorCertificate* certificate = nullptr, std::size_t work_budget = 8'000'000,
               bool observe_inactive = true);
    void connect(CaDiCaL::Solver& solver);
    void enable_algebraic_decisions();

    void notify_assignment(const std::vector<int>& literals) override;
    void notify_new_decision_level() override;
    void notify_backtrack(std::size_t level) override;
    int cb_decide() override;
    int cb_propagate() override;
    int cb_add_reason_clause_lit(int literal) override;
    bool cb_has_external_clause(bool& forgettable) override;
    int cb_add_external_clause_lit() override;
    bool cb_check_found_model(const std::vector<int>& model) override;

private:
    struct Location {
        std::size_t component, column;
    };
    struct State {
        Matrix matrix;
        std::vector<Row> projected;
        std::vector<std::int8_t> values;
        std::optional<PivotProjection> pivots;
        bool disabled = false;
    };
    struct Reason {
        Lemma lemma;
        std::size_t cursor = 0;
    };
    struct DecisionRow {
        std::size_t component;
        std::vector<std::size_t> columns;
    };

    void update(int literal, bool undo);
    Reduction current(const State& state) const;
    bool charge(State& state, std::size_t cost);

    Mode mode_;
    Stats& stats_;
    XorCertificate* certificate_;
    std::size_t work_left_;
    std::vector<State> states_;
    std::map<int, Location> locations_;
    std::set<std::size_t> dirty_;
    std::vector<int> trail_;
    std::vector<std::size_t> levels_;
    std::map<int, Reason> reasons_;
    std::optional<Reason> conflict_;
    std::vector<DecisionRow> decision_rows_;
    unsigned decision_rounds_ = 0;
};

}  // namespace parity
