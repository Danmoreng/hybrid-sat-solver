#include "walk.hpp"

#include <algorithm>
#include <array>
#include <cstdlib>
#include <limits>
#include <random>

namespace {
constexpr std::size_t work_limit = 240'000;

struct Occurrence {
    unsigned clause;
    bool positive;
};
}  // namespace

WalkResult walk_four_cnf(const Cnf& formula, bool stop_early) {
    const auto variables = static_cast<std::size_t>(formula.variables);
    const auto clauses = formula.literals.size() / 5;
    if (variables < 48 || variables > 256 || formula.literals.size() % 5 ||
        clauses * 10 < 84 * variables || clauses * 10 > 105 * variables) {
        return {};
    }
    std::vector<std::vector<Occurrence>> index(variables + 1);
    std::vector<unsigned char> values(variables + 1), satisfied(clauses);
    std::minstd_rand random(421531);
    for (std::size_t var = 1; var <= variables; ++var) {
        values[var] = random() > std::minstd_rand::max() / 2;
    }
    std::vector<unsigned> pending, position(clauses);
    pending.reserve(clauses);
    const auto insert = [&](unsigned clause) {
        position[clause] = static_cast<unsigned>(pending.size());
        pending.push_back(clause);
    };
    const auto erase = [&](unsigned clause) {
        pending[position[clause]] = pending.back();
        position[pending.back()] = position[clause];
        pending.pop_back();
    };
    for (unsigned clause = 0; clause < clauses; ++clause) {
        const auto* row = formula.literals.data() + 5 * clause;
        if (row[4]) {
            return {};
        }
        std::array<int, 4> used{};
        for (unsigned i = 0; i < used.size(); ++i) {
            const int literal = row[i], var = std::abs(literal);
            if (!var || std::find(used.begin(), used.begin() + i, var) != used.begin() + i) {
                return {};
            }
            used[i] = var;
            index[var].push_back({clause, literal > 0});
            satisfied[clause] += values[var] == (literal > 0);
        }
        if (!satisfied[clause]) {
            insert(clause);
        }
    }
    WalkResult result;
    result.initial = result.best = pending.size();
    result.work = variables + 5 * clauses;
    auto best = values;

    while (!pending.empty() && result.work < work_limit) {
        if (stop_early && result.work >= 60'000 && 2 * result.best > result.initial) {
            break;
        }
        const auto clause = pending[random() % pending.size()];
        const auto* row = formula.literals.data() + 5 * clause;
        const auto offset = random() % 4;
        int chosen = 0;
        unsigned best_breaks = std::numeric_limits<unsigned>::max();
        for (unsigned i = 0; i < 4; ++i) {
            const auto variable = std::abs(row[(offset + i) % 4]);
            const auto& affected = index[variable];
            if (affected.size() > work_limit - result.work) {
                break;
            }
            result.work += affected.size();
            unsigned breaks = 0;
            for (const auto& [id, positive] : affected) {
                breaks += satisfied[id] == 1 && values[variable] == positive;
            }
            if (breaks < best_breaks) {
                chosen = variable;
                best_breaks = breaks;
            }
            if (!breaks) {
                break;
            }
        }
        if (!chosen) {
            break;
        }
        if (best_breaks && random() > std::minstd_rand::max() / 2) {
            chosen = std::abs(row[random() % 4]);
        }
        const auto& affected = index[chosen];
        if (affected.size() + variables > work_limit - result.work) {
            break;
        }
        result.work += affected.size();
        values[chosen] ^= 1;
        for (const auto& [id, positive] : affected) {
            if (values[chosen] == positive) {
                if (!satisfied[id]++) {
                    erase(id);
                }
            } else if (!--satisfied[id]) {
                insert(id);
            }
        }
        if (pending.size() < result.best) {
            result.best = pending.size();
            best = values;
            result.work += variables;
        }
    }
    result.assignment.reserve(variables);
    for (int var = 1; var <= formula.variables; ++var) {
        result.assignment.push_back(best[var] ? var : -var);
    }
    return result;
}
