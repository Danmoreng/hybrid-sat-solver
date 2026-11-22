#include "algebra/xor.hpp"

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
}

int main() {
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
    std::cout << "300 exhaustive XOR systems, complete patterns and gate chain passed\n";
}
