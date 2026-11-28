#include "policy.hpp"

#include <algorithm>
#include <array>
#include <cstdlib>
#include <cstdint>
#include <unordered_set>

namespace policy {
namespace {
struct SignedSupport {
    std::array<int, 4> vars{};
    std::uint16_t masks = 0;
};

std::uint64_t support_hash(const std::array<int, 4>& vars) {
    std::uint64_t hash = 0x9e3779b97f4a7c15ULL;
    for (const auto var : vars) hash = (hash ^ static_cast<unsigned>(var)) * 0xbf58476d1ce4e5b9ULL;
    hash ^= hash >> 27;
    return hash * 0x94d049bb133111ebULL;
}

std::array<int, 4> canonical_row(const int* row, std::size_t width) {
    std::array<int, 4> literals{row[0], row[1], row[2], width == 4 ? row[3] : 0};
    const auto order = [&](unsigned a, unsigned b) {
        if (std::abs(literals[a]) > std::abs(literals[b])) std::swap(literals[a], literals[b]);
    };
    order(0, 1);
    if (width == 4) {
        order(2, 3);
        order(0, 2);
        order(1, 3);
    }
    order(1, 2);
    if (width == 3) order(0, 1);
    return literals;
}

FrobeniusPlan::Scan scan_recovery(const Cnf& formula, RecoveryDetection detection) {
    constexpr std::size_t support_limit = 4096;
    std::vector<SignedSupport> table(detection == RecoveryDetection::sampled ? 2 * support_limit : 0);
    std::array<std::size_t, 6> lengths{};
    FrobeniusPlan::Scan scan;
    std::size_t begin = 0;
    for (std::size_t i = 0; i < formula.literals.size(); ++i) {
        if (formula.literals[i]) continue;
        const auto width = i - begin;
        const auto* row = formula.literals.data() + begin;
        begin = i + 1;
        ++lengths[std::min(width, std::size_t{5})];
        if (table.empty() || (width != 3 && width != 4)) continue;
        const auto literals = canonical_row(row, width);
        std::array<int, 4> vars{};
        unsigned signs = 0;
        for (unsigned j = 0; j < width; ++j) {
            vars[j] = std::abs(literals[j]);
            signs |= static_cast<unsigned>(literals[j] < 0) << j;
        }
        if (vars[0] == vars[1] || vars[1] == vars[2] || vars[2] == vars[3]) continue;
        const auto hash = support_hash(vars);
        if ((hash & 63) != 0) continue;
        const auto mask = table.size() - 1;
        auto slot = (hash >> 6) & mask;
        while (table[slot].vars[0] && table[slot].vars != vars) slot = (slot + 1) & mask;
        auto& support = table[slot];
        if (!support.vars[0]) {
            // The number of distinct selected tuples is independent of clause order.
            if (scan.supports == support_limit) {
                return {.reason = "sample_overflow", .supports = support_limit};
            }
            support.vars = vars;
            ++scan.supports;
        }
        support.masks |= static_cast<std::uint16_t>(1U << signs);
    }
    for (const auto count : lengths) scan.clauses += count;
    scan.units = lengths[1];
    scan.binaries = lengths[2];
    scan.long_clauses = lengths[5];
    const auto short_clauses = lengths[2] + lengths[3] + lengths[4];
    const bool shape = scan.clauses >= 128 && !lengths[0] && scan.units && scan.binaries >= 16 &&
                       scan.binaries * 100 >= scan.clauses && scan.long_clauses * 20 <= scan.clauses &&
                       short_clauses * 10 >= 9 * scan.clauses;
    if (!shape) {
        scan.reason = "shape_miss";
        return scan;
    }
    if (detection == RecoveryDetection::shape) {
        scan.reason = "shape";
        scan.recover = true;
        return scan;
    }
    for (const auto& support : table) {
        if (!support.vars[0]) continue;
        const bool four = support.vars[3] != 0;
        const unsigned odd = four ? 0x6996 : 0x96, even = four ? 0x9669 : 0x69;
        const bool complete = (support.masks & odd) == odd || (support.masks & even) == even;
        scan.parity3 += complete && !four;
        scan.parity4 += complete && four;
        if (!complete) {
            const unsigned highest = four ? 15 : 7;
            for (unsigned bit = 0; bit < highest / 2 + 1; ++bit) {
                const auto opposing = (1U << bit) | (1U << (highest - bit));
                if ((support.masks & opposing) == opposing) {
                    ++scan.complementary;
                    break;
                }
            }
        }
    }
    const auto parity = scan.parity3 + scan.parity4;
    scan.recover = parity >= 8 && parity * 8 >= scan.supports;
    scan.reason = scan.recover ? "sampled_parity" : "pattern_miss";
    return scan;
}
}  // namespace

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

FrobeniusPlan plan_frobenius(FrobeniusMode mode, const Cnf& original, const Decision& sample,
                             RecoveryDetection detection) {
    if (mode == FrobeniusMode::off || !original.xors.empty()) return {};
    const auto variables = static_cast<std::size_t>(original.variables);
    const auto tokens = original.literals.size();
    const bool fixed = mode == FrobeniusMode::fixed;
    const bool parity = sample.parity_rows >= 4 && sample.covered_clauses * 5 >= 4 * sample.sampled_clauses;
    const bool circuit = sample.parity_rows >= 8 && sample.covered_clauses * 5 >= 2 * sample.sampled_clauses;
    const bool eligible = variables >= 4096 && variables <= 150'000 && tokens <= 4'000'000;
    FrobeniusPlan plan{
        .recover = eligible && (fixed || circuit),
        .affine = variables >= 24 && variables <= 32'768 && tokens <= 550'000 && (fixed || parity),
        .parity_graph = fixed ? sample.algebra >= parity::Mode::root : parity,
        .miter = variables >= 24 && variables <= 4096 && tokens <= 100'000 && (fixed || circuit),
        .scan = {},
    };
    if (eligible && !plan.recover && detection != RecoveryDetection::prefix) {
        plan.scan = scan_recovery(original, detection);
        plan.recover = plan.scan.recover;
    }
    return plan;
}
}
