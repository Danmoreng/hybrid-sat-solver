#include "policy.hpp"

#include <algorithm>
#include <cstdlib>
#include <cstdint>
#include <unordered_set>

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

Progress plan_progress(ProgressMode mode, const Cnf& original, parity::Mode algebra) {
    Progress plan;
    if (mode == ProgressMode::legacy) return plan;
    const auto vars = static_cast<std::size_t>(original.variables);
    const auto tokens = original.literals.size();
    const bool plain = original.xors.empty();
    const bool sharing_size = plain && vars <= 65'536 && tokens <= 1'200'000;
    const bool recovery_size = plain && vars <= 8192 && tokens <= 120'000;
    const auto density_max = mode == ProgressMode::always ? 105U : 98U;
    plan.walk = plain && algebra == parity::Mode::off && vars >= 48 && vars <= 256 &&
                tokens % 5 == 0 && 84 * vars <= 10 * (tokens / 5) && 10 * (tokens / 5) <= density_max * vars;
    plan.parity_graph = algebra >= parity::Mode::root;
    if (mode == ProgressMode::always) {
        plan.share = sharing_size;
        plan.recover = recovery_size;
        return plan;
    }
    if (!sharing_size || tokens < 96) return plan;

    const auto pair = [](int a, int b) {
        if (a > b) std::swap(a, b);
        return (std::uint64_t(static_cast<std::uint32_t>(a)) << 32) | static_cast<std::uint32_t>(b);
    };
    std::unordered_set<std::uint64_t> binaries;
    std::vector<std::array<int, 3>> triples;
    std::size_t begin = 0, binary_count = 0;
    const auto cap = std::min(tokens, std::size_t{8192});
    for (std::size_t i = 0; i < cap && plan.clauses < 1024; ++i) {
        if (original.literals[i]) continue;
        const auto* row = original.literals.data() + begin;
        ++plan.clauses;
        if (i - begin == 2) {
            ++binary_count;
            binaries.insert(pair(row[0], row[1]));
        } else if (i - begin == 3 && std::abs(row[0]) != std::abs(row[1]) &&
                   std::abs(row[0]) != std::abs(row[2]) && std::abs(row[1]) != std::abs(row[2])) {
            triples.push_back({row[0], row[1], row[2]});
        }
        begin = i + 1;
    }
    if (binary_count * 4 < plan.clauses || triples.size() < 16) return plan;
    std::unordered_set<std::uint64_t> supports;
    for (const auto& row : triples) {
        bool complete = false, ascending = false;
        for (unsigned i = 0; i < row.size(); ++i) {
            const int out = row[i], a = -row[(i + 1) % 3], b = -row[(i + 2) % 3];
            plan.repeated_pairs += !supports.insert(pair(a, b)).second;
            if (binaries.contains(pair(-out, a)) && binaries.contains(pair(-out, b))) {
                complete = true;
                ascending |= std::abs(out) > std::max(std::abs(a), std::abs(b));
            }
        }
        plan.complete_gates += complete;
        plan.ascending_gates += ascending;
    }
    plan.share = plan.repeated_pairs >= 24;
    plan.recover = recovery_size && plan.complete_gates >= 24 &&
                   20 * plan.ascending_gates >= 19 * plan.complete_gates;
    return plan;
}

FrobeniusPlan plan_frobenius(FrobeniusMode mode, const Cnf& original, const Decision& sample) {
    if (mode == FrobeniusMode::off || !original.xors.empty()) return {};
    const auto variables = static_cast<std::size_t>(original.variables);
    const auto tokens = original.literals.size();
    const bool fixed = mode == FrobeniusMode::fixed;
    const bool parity = sample.parity_rows >= 4 && sample.covered_clauses * 5 >= 4 * sample.sampled_clauses;
    const bool circuit = sample.parity_rows >= 8 && sample.covered_clauses * 5 >= 2 * sample.sampled_clauses;
    return {
        .recover = variables >= 4096 && variables <= 150'000 && tokens <= 4'000'000 && (fixed || circuit),
        .affine = variables >= 24 && variables <= 32'768 && tokens <= 550'000 && (fixed || parity),
        .parity_graph = fixed ? sample.algebra >= parity::Mode::root : parity,
        .miter = variables >= 24 && variables <= 4096 && tokens <= 100'000 && (fixed || circuit),
    };
}
}
