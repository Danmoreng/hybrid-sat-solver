#include "policy.hpp"

#include <algorithm>
#include <cstdint>

namespace policy {
Decision select(Mode mode, const Cnf& original) {
    using Xor = parity::Mode;
    using Components = decomposition::Mode;
    switch (mode) {
    case Mode::off:
        return {Xor::off, Components::off, "disabled"};
    case Mode::fixed:
        return {Xor::root, Components::off, "fixed_root"};
    case Mode::always:
        return {Xor::trail, Components::symbolic, "always_enabled"};
    case Mode::adaptive:
    case Mode::adaptive_pivot:
        break;
    }
    const auto search = mode == Mode::adaptive_pivot ? Xor::pivot : Xor::trail;

    constexpr std::size_t token_limit = 8192;
    constexpr std::size_t clause_limit = 1024;
    const bool native = !original.xors.empty();
    const std::size_t tokens = std::min(original.literals.size(), token_limit);
    std::size_t end = 0;
    std::size_t clauses = 0;
    bool units_only = true;
    for (std::size_t i = 0; i < tokens && clauses < clause_limit; ++i) {
        if (original.literals[i] == 0) {
            units_only &= i == end + 1;
            end = i + 1;
            ++clauses;
        }
    }
    const bool complete = end == original.literals.size();
    if (native) {
        if (complete && units_only) {
            return {Xor::root, Components::exact, "native_affine", clauses, original.xors.size()};
        }
        return {search, Components::off, "native_mixed", clauses, original.xors.size()};
    }

    Decision decision{Xor::off, Components::off, "no_substantial_parity", clauses};
    if (clauses < 16) {
        return decision;
    }
    const Cnf sample{original.variables, {original.literals.begin(), original.literals.begin() + end}, {}};
    std::vector<std::uint8_t> covered(clauses + 1);
    for (const auto& row : parity::extract(sample)) {
        if (row.vars.size() < 3) {
            continue;
        }
        ++decision.parity_rows;
        for (const std::size_t id : row.clauses) {
            covered[id] = 1;
        }
    }
    decision.covered_clauses = std::ranges::count(covered, 1);
    if (decision.parity_rows >= 4 && decision.covered_clauses * 4 >= clauses) {
        if (complete && decision.covered_clauses == clauses) {
            decision.algebra = Xor::root;
            decision.reason = "clausal_affine";
        } else {
            decision.algebra = search;
            decision.reason = "clausal_mixed";
        }
    }
    return decision;
}
}
