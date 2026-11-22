#include "algebra/pb.hpp"

#include <algorithm>
#include <array>
#include <bit>
#include <charconv>
#include <cstdlib>
#include <limits>
#include <map>
#include <numeric>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>

namespace pb {
namespace {
std::int64_t integer(std::string_view token) {
    std::int64_t value = 0;
    const auto [end, error] = std::from_chars(token.data(), token.data() + token.size(), value);
    if (error != std::errc{} || end != token.data() + token.size()) {
        throw std::runtime_error("invalid pseudo-Boolean integer");
    }
    return value;
}

Relation relation(std::string_view token) {
    if (token == "<=") {
        return Relation::at_most;
    }
    if (token == ">=") {
        return Relation::at_least;
    }
    if (token == "=") {
        return Relation::equal;
    }
    throw std::runtime_error("expected a pseudo-Boolean <=, >= or = relation");
}

struct Row {
    std::vector<Term> terms;
    std::uint64_t constant = 0;
};

Row canonical(const Constraint& constraint) {
    std::map<int, std::array<std::uint64_t, 2>> weights;
    for (const auto& term : constraint.terms) {
        weights[std::abs(term.literal)][term.literal < 0] += term.weight;
    }
    Row row;
    row.terms.reserve(weights.size());
    for (const auto& [var, pair] : weights) {
        const auto [positive, negative] = pair;
        row.constant += std::min(positive, negative);
        if (positive > negative) {
            row.terms.push_back({var, positive - negative});
        } else if (negative > positive) {
            row.terms.push_back({-var, negative - positive});
        }
    }
    return row;
}

bool possible(const Constraint& constraint, std::uint64_t minimum, std::uint64_t maximum) {
    if (constraint.bound < 0) {
        return constraint.relation == Relation::at_least;
    }
    const auto bound = std::uint64_t(constraint.bound);
    return (constraint.relation == Relation::at_most || maximum >= bound) &&
           (constraint.relation == Relation::at_least || minimum <= bound);
}

bool full_adder(const Constraint& constraint, const Row& canonical_row) {
    return constraint.relation == Relation::equal && constraint.bound == 3 &&
           constraint.terms.size() == 5 && canonical_row.terms.size() == 5 &&
           std::ranges::count(constraint.terms, std::uint64_t(1), &Term::weight) == 4 &&
           constraint.total == 6;
}

std::uint32_t adder_assignments(const Constraint& constraint, std::span<const std::int8_t> assigned) {
    std::uint32_t feasible = 0;
    for (unsigned mask = 0; mask < 32; ++mask) {
        bool compatible = true;
        std::uint64_t sum = 0;
        for (std::size_t i = 0; i < constraint.terms.size(); ++i) {
            const auto [literal, weight] = constraint.terms[i];
            const auto known = assigned[std::abs(literal)];
            const bool truth = mask & (1U << i);
            compatible &= !known || truth == ((known > 0) == (literal > 0));
            if (truth) {
                sum += weight;
            }
        }
        if (compatible && sum == 3) {
            feasible |= std::uint32_t(1) << mask;
        }
    }
    return feasible;
}

void emit_carry_clauses(const Constraint& constraint, std::size_t row, std::span<const std::int8_t> assigned,
                        std::set<std::pair<int, int>>& seen, Trace& trace) {
    const auto feasible = adder_assignments(constraint, assigned);
    if (!feasible) {
        trace.steps.push_back({row, 0, 0, true});
        return;
    }
    for (std::size_t i = 0; i < constraint.terms.size(); ++i) {
        const auto a = constraint.terms[i].literal;
        if (assigned[std::abs(a)]) {
            continue;
        }
        for (std::size_t j = i + 1; j < constraint.terms.size(); ++j) {
            const auto b = constraint.terms[j].literal;
            if (assigned[std::abs(b)]) {
                continue;
            }
            unsigned seen_assignments = 0;
            for (auto masks = feasible; masks; masks &= masks - 1) {
                const auto mask = unsigned(std::countr_zero(masks));
                const auto pair = ((mask >> i) & 1U) + 2 * ((mask >> j) & 1U);
                seen_assignments |= 1U << pair;
            }
            for (unsigned pair = 0; pair < 4; ++pair) {
                if (seen_assignments & (1U << pair)) {
                    continue;
                }
                const int x = pair & 1 ? -a : a;
                const int y = pair & 2 ? -b : b;
                const auto [first, second] = std::minmax(x, y);
                if (seen.emplace(first, second).second) {
                    trace.steps.push_back({row, first, second, true});
                }
            }
        }
    }
}

bool checked_add(std::int64_t a, std::int64_t b, std::int64_t& result) {
    using Limits = std::numeric_limits<std::int64_t>;
    if ((b > 0 && a > Limits::max() - b) || (b < 0 && a < Limits::min() - b)) {
        return false;
    }
    result = a + b;
    return true;
}

bool checked_subtract(std::int64_t a, std::int64_t b, std::int64_t& result) {
    using Limits = std::numeric_limits<std::int64_t>;
    if ((b > 0 && a < Limits::min() + b) || (b < 0 && a > Limits::max() + b)) {
        return false;
    }
    result = a - b;
    return true;
}

struct Inequality {
    std::size_t source;
    bool upper;
    std::int64_t bound = 0;
    std::vector<std::pair<int, std::int64_t>> coefficients;
};

std::optional<Inequality> orient(const Constraint& original, const Row& row, std::size_t source, bool upper) {
    Inequality result{source, upper, 0, {}};
    auto constant = row.constant;
    std::int64_t divisor = 0;
    for (const auto term : row.terms) {
        if (term.literal < 0) {
            constant += term.weight;
        }
        const auto value = static_cast<std::int64_t>(term.weight);
        result.coefficients.emplace_back(std::abs(term.literal), (term.literal > 0) != upper ? value : -value);
        divisor = std::gcd(divisor, value);
    }
    const auto offset = static_cast<std::int64_t>(constant);
    if (!(upper ? checked_subtract(offset, original.bound, result.bound)
                : checked_subtract(original.bound, offset, result.bound))) {
        return std::nullopt;
    }
    if (divisor > 1) {
        const bool round_up = result.bound > 0 && result.bound % divisor != 0;
        result.bound = result.bound / divisor + round_up;
        for (auto& [_, weight] : result.coefficients) {
            weight /= divisor;
        }
    }
    return result;
}

std::optional<bool> inconsistent_sum(const Inequality& left, const Inequality& right,
                                     std::span<const std::int8_t> assigned) {
    std::int64_t bound = 0;
    if (!checked_add(left.bound, right.bound, bound)) {
        return std::nullopt;
    }
    std::int64_t maximum = 0;
    auto a = left.coefficients.begin();
    auto b = right.coefficients.begin();
    while (a != left.coefficients.end() || b != right.coefficients.end()) {
        const auto next_a = a == left.coefficients.end() ? std::numeric_limits<int>::max() : a->first;
        const auto next_b = b == right.coefficients.end() ? std::numeric_limits<int>::max() : b->first;
        const auto var = std::min(next_a, next_b);
        std::int64_t weight = 0;
        if (var == next_a) {
            weight = a++->second;
        }
        if (var == next_b && !checked_add(weight, b++->second, weight)) {
            return std::nullopt;
        }
        const auto value = assigned[var];
        if ((value > 0 || (!value && weight > 0)) && !checked_add(maximum, weight, maximum)) {
            return std::nullopt;
        }
    }
    return maximum < bound;
}
}  // namespace

System read(std::istream& input) {
    System system;
    std::int64_t expected = -1;
    std::string line;
    while (std::getline(input, line)) {
        std::istringstream row(line);
        std::string token;
        if (!(row >> token) || token.starts_with('c')) {
            continue;
        }
        if (expected < 0) {
            std::string format, variables, count, extra;
            if (token != "p" || !(row >> format >> variables >> count) || format != "pb" || row >> extra) {
                throw std::runtime_error("expected p pb <variables> <constraints>");
            }
            const auto maximum = integer(variables);
            expected = integer(count);
            if (maximum < 0 || maximum >= std::numeric_limits<int>::max() || expected < 0) {
                throw std::runtime_error("invalid pseudo-Boolean dimensions");
            }
            system.variables = static_cast<std::size_t>(maximum);
            continue;
        }
        const auto kind = relation(token);
        if (!(row >> token) || system.constraints.size() >= std::uint64_t(expected)) {
            throw std::runtime_error("invalid pseudo-Boolean row count or missing bound");
        }
        Constraint constraint{kind, integer(token), {}, 0};
        while (row >> token && token != "0") {
            const auto separator = token.find(':');
            if (separator == std::string::npos || separator == 0 || separator + 1 == token.size()) {
                throw std::runtime_error("expected a coefficient:signed-literal pair");
            }
            const std::string_view field(token);
            const auto weight = integer(field.substr(0, separator));
            const auto literal = integer(field.substr(separator + 1));
            const auto maximum = static_cast<std::int64_t>(system.variables);
            if (weight <= 0 || !literal || literal < -maximum || literal > maximum) {
                throw std::runtime_error("pseudo-Boolean coefficient or literal outside supported range");
            }
            constexpr auto weight_limit = std::uint64_t(std::numeric_limits<std::int64_t>::max());
            if (std::uint64_t(weight) > weight_limit - constraint.total) {
                throw std::runtime_error("pseudo-Boolean coefficient total exceeds signed 64-bit range");
            }
            constraint.terms.push_back({static_cast<int>(literal), std::uint64_t(weight)});
            constraint.total += std::uint64_t(weight);
        }
        if (token != "0" || row >> token) {
            throw std::runtime_error("pseudo-Boolean row requires a final zero");
        }
        system.constraints.push_back(std::move(constraint));
    }
    if (!input.eof() || expected < 0 || system.constraints.size() != std::uint64_t(expected)) {
        throw std::runtime_error("incomplete pseudo-Boolean system");
    }
    return system;
}

void require_assumptions(const System& system, std::span<const int> assumptions) {
    const auto maximum = static_cast<int>(system.variables);
    for (const int lit : assumptions) {
        if (!lit || lit < -maximum || lit > maximum) {
            throw std::runtime_error("assumption outside pseudo-Boolean variables");
        }
    }
}

Trace derive(const System& system, std::span<const int> assumptions, Method method) {
    require_assumptions(system, assumptions);
    constexpr std::size_t limit = 1'000'000;
    Trace trace;
    if (method == Method::off) {
        return trace;
    }
    std::vector<std::int8_t> assigned(system.variables + 1);
    for (const auto lit : assumptions) {
        auto& value = assigned[std::abs(lit)];
        const int target = lit > 0 ? 1 : -1;
        if (value && value != target) {
            // The complete query already contains both incompatible assumptions.
            return trace;
        }
        value = static_cast<std::int8_t>(target);
    }
    const auto charge = [&](std::size_t count) {
        if (count > limit - trace.work) {
            trace.exhausted = true;
            return false;
        }
        trace.work += count;
        return true;
    };
    std::vector<Row> rows;
    for (const auto& constraint : system.constraints) {
        if (!charge(constraint.terms.size() + 1)) {
            return trace;
        }
        rows.push_back(canonical(constraint));
    }
    std::size_t old = 0;
    do {
        old = trace.steps.size();
        for (std::size_t index = 0; index < rows.size(); ++index) {
            const auto& row = rows[index];
            const auto& constraint = system.constraints[index];
            if (!charge(row.terms.size() * 2 + 1)) {
                return trace;
            }
            auto minimum = row.constant;
            auto maximum = row.constant;
            for (const auto term : row.terms) {
                const auto value = assigned[std::abs(term.literal)];
                if (!value) {
                    maximum += term.weight;
                } else if ((value > 0) == (term.literal > 0)) {
                    maximum += term.weight;
                    minimum += term.weight;
                }
            }
            if (!possible(constraint, minimum, maximum)) {
                trace.steps.push_back({index + 1, 0});
                return trace;
            }
            for (const auto term : row.terms) {
                auto& value = assigned[std::abs(term.literal)];
                if (value) {
                    continue;
                }
                int inferred = 0;
                if (!possible(constraint, minimum, maximum - term.weight)) {
                    inferred = term.literal;
                } else if (!possible(constraint, minimum + term.weight, maximum)) {
                    inferred = -term.literal;
                }
                if (inferred) {
                    value = inferred > 0 ? 1 : -1;
                    trace.steps.push_back({index + 1, inferred});
                }
            }
        }
    } while (old != trace.steps.size());
    if (method == Method::carry) {
        std::set<std::pair<int, int>> seen;
        for (std::size_t index = 0; index < rows.size(); ++index) {
            const auto& constraint = system.constraints[index];
            if (!full_adder(constraint, rows[index])) {
                continue;
            }
            if (!charge(520)) {
                return trace;
            }
            emit_carry_clauses(constraint, index + 1, assigned, seen, trace);
            if (trace.contradiction()) {
                return trace;
            }
        }
    } else if (method == Method::cuts) {
        constexpr std::size_t orientation_limit = 128;
        std::vector<Inequality> inequalities;
        for (std::size_t index = 0; index < rows.size() && inequalities.size() < orientation_limit; ++index) {
            const auto& source = system.constraints[index];
            for (const bool upper : {false, true}) {
                if ((upper && source.relation == Relation::at_least) ||
                    (!upper && source.relation == Relation::at_most) || inequalities.size() == orientation_limit) {
                    continue;
                }
                if (!charge(rows[index].terms.size() + 1)) {
                    return trace;
                }
                auto inequality = orient(source, rows[index], index + 1, upper);
                if (inequality) {
                    inequalities.push_back(std::move(*inequality));
                } else {
                    ++trace.overflow_skips;
                }
            }
        }
        for (std::size_t right = 1; right < inequalities.size(); ++right) {
            const auto& b = inequalities[right];
            for (std::size_t left = 0; left < right; ++left) {
                const auto& a = inequalities[left];
                if (a.source == b.source) {
                    continue;
                }
                if (!charge(a.coefficients.size() + b.coefficients.size() + 1)) {
                    return trace;
                }
                ++trace.cut_pairs;
                const auto inconsistent = inconsistent_sum(a, b, assigned);
                if (!inconsistent) {
                    ++trace.overflow_skips;
                } else if (*inconsistent) {
                    trace.cut = Cut{a.source, b.source, a.upper, b.upper};
                    return trace;
                }
            }
        }
    }
    return trace;
}

void write_trace(const Trace& trace, std::ostream& output) {
    const bool extended = trace.cut || std::ranges::any_of(trace.steps, &Step::carry);
    const int version = trace.cut ? 3 : extended ? 2 : 1;
    output << "p pb-slack " << version << ' ' << trace.steps.size() + trace.cut.has_value() << '\n';
    for (const auto step : trace.steps) {
        if (extended) {
            output << (step.carry ? "carry " : "slack ");
        }
        output << step.row << ' ' << step.literal;
        if (step.carry) {
            output << ' ' << step.other;
        }
        output << '\n';
    }
    if (trace.cut) {
        const auto cut = *trace.cut;
        output << "cut " << cut.left << ' ' << (cut.left_upper ? "<=" : ">=") << ' '
               << cut.right << ' ' << (cut.right_upper ? "<=" : ">=") << '\n';
    }
}

}  // namespace pb
