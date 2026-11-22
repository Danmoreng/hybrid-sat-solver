#include "counting.hpp"

#include <algorithm>
#include <chrono>
#include <cstdint>
#include <cstdlib>
#include <fstream>
#include <span>
#include <utility>

namespace {
using Matrix = std::vector<std::vector<int>>;

Matrix capacity_groups(const Cnf& formula) {
    // Bound the scan, adjacency lists and worst-case extension proof independently.
    if (formula.variables > 4096 || formula.literals.size() > 100'000) {
        return {};
    }
    std::vector<int> owner(formula.variables + 1, -1);
    Matrix neighbors(formula.variables + 1);
    Matrix demands;
    std::size_t start = 0;
    for (std::size_t end = 0; end < formula.literals.size(); ++end) {
        if (formula.literals[end]) continue;
        const auto clause = std::span(formula.literals).subspan(start, end - start);
        start = end + 1;
        if (clause.size() == 2 && clause[0] < 0 && clause[1] < 0) {
            neighbors[-clause[0]].push_back(-clause[1]);
            neighbors[-clause[1]].push_back(-clause[0]);
            continue;
        }
        if (clause.size() < 2 || clause.size() > 24 || demands.size() >= 25 ||
            (!demands.empty() && demands.front().size() != clause.size())) return {};
        for (int variable : clause) {
            if (variable <= 0 || owner[variable] != -1) return {};
            owner[variable] = static_cast<int>(demands.size());
        }
        demands.emplace_back(clause.begin(), clause.end());
    }
    if (demands.empty() || demands.size() != demands.front().size() + 1) return {};

    const auto width = demands.front().size();
    Matrix aligned(demands.size(), std::vector<int>(width));
    for (std::size_t col = 0; col < width; ++col) {
        const int first = demands.front()[col];
        aligned[0][col] = first;
        for (const int other : neighbors[first]) {
            if (owner[other] <= 0) continue;
            auto& slot = aligned[owner[other]][col];
            if (slot && slot != other) return {};
            slot = other;
        }
    }
    for (std::size_t row = 0; row < aligned.size(); ++row) {
        auto actual = aligned[row], required = demands[row];
        std::ranges::sort(actual);
        std::ranges::sort(required);
        if (actual != required) return {};
    }
    for (auto& adjacent : neighbors) std::ranges::sort(adjacent);
    for (std::size_t col = 0; col < width; ++col) {
        for (std::size_t i = 1; i < aligned.size(); ++i) {
            const auto& adjacent = neighbors[aligned[i][col]];
            for (std::size_t j = 0; j < i; ++j) {
                if (!std::ranges::binary_search(adjacent, aligned[j][col])) return {};
            }
        }
    }
    return aligned;
}

class Drat {
    std::ofstream out;
public:
    explicit Drat(const char* path) {
        out.exceptions(std::ios::badbit | std::ios::failbit);
        out.open(path, std::ios::binary);
    }
    void add(std::span<const int> clause) {
        out.put('a');
        for (const int literal : clause) {
            auto code = static_cast<std::uint32_t>(2 * std::abs(literal) + (literal < 0));
            while (code >= 128) {
                out.put(static_cast<char>((code & 127) | 128));
                code >>= 7;
            }
            out.put(static_cast<char>(code));
        }
        out.put(0);
    }
    void add(std::initializer_list<int> clause) { add(std::span(clause)); }
    void finish() { add({}); out.close(); }
};

void write_refutation(Matrix cells, int variable, const char* path, double* proof_close_seconds) {
    Drat proof(path);
    while (cells.front().size() > 1) {
        const auto width = cells.front().size() - 1;
        Matrix next(cells.size() - 1, std::vector<int>(width));
        for (std::size_t i = 0; i < next.size(); ++i) {
            for (std::size_t col = 0; col < width; ++col) {
                // Remove the last demand and capacity group. If i used the removed
                // group, redirect it into the group occupied by the last demand.
                const int x = cells[i][col], last = cells[i].back(), target = cells.back()[col];
                const int q = next[i][col] = ++variable;
                proof.add({q, -x});
                proof.add({q, -last, -target});
                proof.add({-q, x, last});
                proof.add({-q, x, target});
            }
            proof.add(next[i]);
        }
        for (std::size_t col = 0; col < width; ++col) {
            for (std::size_t i = 1; i < next.size(); ++i) {
                for (std::size_t j = 0; j < i; ++j) {
                    const int a = -next[i][col], b = -next[j][col];
                    // Split on the original occupants to make each step unit-checkable.
                    proof.add({a, b, -cells[i][col]});
                    proof.add({a, b, -cells[j][col]});
                    proof.add({a, b});
                }
            }
        }
        cells = std::move(next);
    }
    using Clock = std::chrono::steady_clock;
    const auto before = Clock::now();
    proof.finish();
    if (proof_close_seconds) {
        *proof_close_seconds = std::chrono::duration<double>(Clock::now() - before).count();
    }
}
}  // namespace

bool refute_counting(const Cnf& formula, const char* proof_path, double* proof_close_seconds) {
    auto cells = capacity_groups(formula);
    if (cells.empty()) return false;
    if (proof_path) write_refutation(std::move(cells), formula.variables, proof_path, proof_close_seconds);
    return true;
}
