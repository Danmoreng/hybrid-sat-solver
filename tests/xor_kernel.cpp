#include "algebra/xor.hpp"
#include "algebra/pivot.hpp"

#include <algorithm>
#include <bit>
#include <cstdlib>
#include <iostream>
#include <numeric>
#include <random>
#include <stdexcept>

using namespace parity;

namespace {
void require(bool condition, const char* message) {
    if (!condition) {
        throw std::runtime_error(message);
    }
}

bool eval(const Equation& row, unsigned assignment) {
    bool value = false;
    for (const int var : row.vars) {
        value ^= (assignment >> (var - 1)) & 1U;
    }
    return value == row.rhs;
}

bool satisfies(const Lemma& lemma, unsigned assignment) {
    return std::ranges::any_of(lemma.clause, [assignment](int lit) {
        return bool((assignment >> (std::abs(lit) - 1)) & 1U) == (lit > 0);
    });
}

void test_matrix(const Matrix& matrix, const std::vector<Equation>& rows, unsigned size) {
    Stats stats;
    const auto result = reduce(matrix.rows, matrix.vars.size());
    const auto lemmas = root_lemmas(matrix, stats);
    unsigned models = 0;
    for (unsigned assignment = 0; assignment < (1U << size); ++assignment) {
        models += std::ranges::all_of(matrix.origins, [&](auto id) { return eval(rows[id], assignment); });
        for (const auto& lemma : lemmas) {
            require(satisfies(lemma, assignment) ||
                    !std::ranges::all_of(lemma.origins, [&](auto id) { return eval(rows[id], assignment); }),
                    "invalid root explanation under exhaustive oracle");
        }
    }
    require(result.inconsistent == (models == 0), "wrong consistency");
    require(!models || models == (1U << (size - result.rank)), "wrong rank");
    if (!models) {
        return;
    }
    // RREF gives a model when free variables are zero.
    unsigned model = 0;
    for (std::size_t index = 0; index < result.rank; ++index) {
        const auto& row = result.rows[index];
        for (std::size_t col = 0; col < matrix.vars.size(); ++col) {
            if (bit(row.variables, col)) {
                model |= unsigned(row.rhs) << (matrix.vars[col] - 1);
                break;
            }
        }
    }
    require(std::ranges::all_of(matrix.origins, [&](auto id) { return eval(rows[id], model); }),
            "invalid particular solution");
}

void test_extract_index() {
    Cnf cnf{24, {1, 0, -1, 0, 1, 0, 5, -5, 0, 8, 8, 0, 0}, {}};
    std::mt19937 random(591345);
    for (unsigned width = 2; width <= pattern_width; ++width) {
        for (unsigned mask = 0; mask < (1U << width); ++mask) {
            if (width != 4 && (std::popcount(mask) & 1)) continue;
            std::vector<int> clause;
            for (unsigned pin = 0; pin < width; ++pin) {
                const int variable = static_cast<int>(2 * pin + 2);
                clause.push_back(mask & (1U << pin) ? -variable : variable);
            }
            std::ranges::shuffle(clause, random);
            for (unsigned copies = 0; copies < 2; ++copies) {
                cnf.literals.insert(cnf.literals.end(), clause.begin(), clause.end());
                cnf.literals.push_back(0);
            }
        }
    }
    const auto clauses = std::ranges::count(cnf.literals, 0);
    cnf.literals.resize(cnf.literals.size() + (100'000 - clauses), 0);
    cnf.literals.insert(cnf.literals.end(), {24, 0});
    const auto reference = extract(cnf, ExtractIndex::tree);
    const auto candidate = extract(cnf, ExtractIndex::flat);
    require(reference.size() == pattern_width + 3, "unexpected reference equations");
    require(candidate.size() == reference.size(), "flat XOR group size differs");
    for (std::size_t i = 0; i < reference.size(); ++i) {
        require(reference[i].vars == candidate[i].vars && reference[i].rhs == candidate[i].rhs &&
                reference[i].clauses == candidate[i].clauses, "flat XOR clause provenance differs");
    }
}

void test_pivots() {
    std::mt19937 random(941377);
    for (const std::size_t columns : {8, 17, 63, 64, 65, 127, 128, 129, 255, 256}) {
        std::vector<Row> original(24);
        for (std::size_t i = 0; i < original.size(); ++i) {
            toggle(original[i].origins, i);
            original[i].rhs = random() % 2;
            for (std::size_t col = 0; col < columns; ++col) {
                if (random() % 7 == 0) {
                    toggle(original[i].variables, col);
                }
            }
        }
        std::array bases{PivotProjection(original, columns), PivotProjection(original, columns, PivotLookup::indexed),
                         PivotProjection(original, columns, PivotLookup::adaptive)};
        std::vector<std::size_t> order(columns);
        std::iota(order.begin(), order.end(), 0);
        std::ranges::shuffle(order, random);
        std::vector<int> assigned(columns, -1);
        const auto check = [&](const PivotProjection& basis) {
            auto projected = original;
            for (std::size_t col = 0; col < columns; ++col) {
                if (assigned[col] >= 0) {
                    substitute(projected, original, col, assigned[col] != 0);
                }
            }
            const auto reference = reduce(projected, columns);
            require(bool(basis.conflict()) == reference.inconsistent, "pivot inconsistency differs from fresh reduction");
            const auto rank = std::ranges::count_if(basis.rows(), [](const Row& row) {
                return weight(row.variables) > 0;
            });
            require(static_cast<std::size_t>(rank) == reference.rank, "pivot rank differs from fresh reduction");
            for (const auto& row : basis.rows()) {
                Row expected;
                for (std::size_t i = 0; i < projected.size(); ++i) {
                    if (bit(row.origins, i)) {
                        for (std::size_t word = 0; word < row.variables.size(); ++word) {
                            expected.variables[word] ^= projected[i].variables[word];
                        }
                        expected.rhs ^= projected[i].rhs;
                    }
                }
                require(row.variables == expected.variables && row.rhs == expected.rhs,
                        "pivot row failed provenance reconstruction");
            }
            if (!reference.inconsistent) {
                const auto first = std::ranges::find_if(reference.rows, [](const Row& row) {
                    return weight(row.variables) == 1;
                });
                const auto unit = basis.unit();
                require(bool(unit) == (first != reference.rows.end()), "pivot unit differs from fresh reduction");
                require(!unit || (unit->variables == first->variables && unit->rhs == first->rhs),
                        "pivot unit has the wrong literal");
            }
        };
        for (const auto& basis : bases) {
            check(basis);
        }
        for (const auto column : order) {
            assigned[column] = random() % 2;
            for (auto& basis : bases) {
                basis.assign(column, assigned[column] != 0);
                check(basis);
            }
        }
        for (auto it = order.rbegin(); it != order.rend(); ++it) {
            assigned[*it] = -1;
            for (auto& basis : bases) {
                basis.undo(*it);
                check(basis);
            }
        }
    }

    std::vector<Row> sparse(24);
    for (std::size_t row = 0; row < sparse.size(); ++row) {
        toggle(sparse[row].variables, row);
        toggle(sparse[row].variables, row + 64);
        toggle(sparse[row].origins, row);
    }
    PivotProjection adaptive(sparse, 128, PivotLookup::adaptive);
    require(adaptive.indexed(), "sparse matrix should start indexed");
    for (std::size_t col = 0; col < 128; ++col) {
        adaptive.assign(col, false);
    }
    require(!adaptive.indexed() && !adaptive.conflict(), "closed matrix should drop its sparse index");
    for (std::size_t col = 128; col > 0; --col) {
        adaptive.undo(col - 1);
    }
    require(adaptive.indexed(), "undo must allow sparse index reconstruction");
    for (std::size_t row = 0; row < sparse.size(); ++row) {
        require(adaptive.rows()[row].variables == sparse[row].variables &&
                adaptive.rows()[row].origins == sparse[row].origins && !adaptive.rows()[row].rhs,
                "undo across an index transition failed to restore the basis");
    }
}

void test_split() {
    std::vector<Equation> equations;
    for (int var = 1; var < 600; ++var) {
        equations.push_back({{var, var + 1}, bool(var % 2), {}});
    }
    std::vector<int> wide(257);
    std::iota(wide.begin(), wide.end(), 1);
    equations.push_back({wide, false, {}});
    Stats stats;
    std::vector<Matrix> blocks;
    const auto complete = partition(equations, stats, &blocks);
    require(complete.empty() && stats.omitted == 1 && stats.split_groups == 1 &&
            stats.split_blocks == 3 && stats.split_skipped_rows == 1, "unexpected oversized partition");
    std::vector<unsigned> coverage(equations.size());
    for (const auto& part : blocks) {
        require(part.vars.size() <= matrix_limit && part.rows.size() <= matrix_limit, "split block exceeded limits");
        for (const auto origin : part.origins) {
            ++coverage[origin];
        }
    }
    require(coverage.back() == 0 &&
            std::ranges::all_of(std::span(coverage).first(coverage.size() - 1), [](auto count) { return count != 0; }) &&
            std::ranges::any_of(coverage, [](auto count) { return count > 1; }),
            "split lost an admissible row or omitted the overlap");
}
}

int main() {
    test_extract_index();
    test_pivots();
    test_split();
    std::mt19937 random(846102);
    for (unsigned n = 0; n < 300; ++n) {
        const unsigned size = 1 + random() % 8;
        std::vector<Equation> rows;
        for (unsigned i = 0, count = 1 + random() % 12; i < count; ++i) {
            std::vector<int> literals;
            for (unsigned j = 0, width = random() % (size + 4); j < width; ++j) {
                const int var = 1 + random() % size;
                literals.push_back(random() & 1 ? var : -var);
            }
            const auto row = normalize(literals);
            for (unsigned assignment = 0; assignment < (1U << size); ++assignment) {
                bool value = false;
                for (const auto lit : literals) {
                    value ^= bool((assignment >> (std::abs(lit) - 1)) & 1U) == (lit > 0);
                }
                require(eval(row, assignment) == value, "signed normalization failure");
            }
            rows.push_back(row);
        }
        Stats stats;
        for (const auto& matrix : partition(rows, stats)) {
            test_matrix(matrix, rows, size);
        }
    }
    Cnf incomplete{3, {1, 2, 3, 0, 1, -2, -3, 0, -1, 2, -3, 0,
                       3, 2, 1, 0, 1, -1, 0}, {}};
    require(extract(incomplete).empty(), "partial, duplicate or tautological pattern recovered");
    incomplete.literals.insert(incomplete.literals.end(), {-1, -2, 3, 0});
    const auto recovered = extract(incomplete);
    require(recovered.size() == 1 && recovered.front().rhs &&
            recovered.front().clauses.size() == 4, "complete pattern missing");
    Cnf chain{7, {}, {}};
    const std::vector<Equation> long_xor{{{1, 2, 3, 4, 5, 6, 7}, true, {}}};
    encode(long_xor, chain.variables, chain.literals);
    for (int var = 1; var < 7; ++var) {
        chain.literals.insert(chain.literals.end(), {-var, 0});
    }
    const auto gate_rows = extract(chain);
    Stats chain_stats;
    const auto components = partition(gate_rows, chain_stats);
    require(components.size() == 1, "XOR gate chain was not connected");
    const auto gate_lemmas = root_lemmas(components[0], chain_stats);
    require(std::ranges::any_of(gate_lemmas, [](const auto& lemma) {
        return lemma.clause == std::vector<int>{7};
    }), "missed unit across connected XOR gates");
    std::cout << "300 exhaustive XOR systems, incremental pivots, complete patterns and gate chain passed\n";
}
