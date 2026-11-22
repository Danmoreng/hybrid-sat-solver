#include "circuit/cardinality.hpp"
#include "algebra/pb.hpp"

#include <algorithm>
#include <bit>
#include <charconv>
#include <cstdlib>
#include <limits>
#include <map>
#include <sstream>
#include <stdexcept>
#include <string>
#include <tuple>

namespace cardinality {
namespace {
using circuit::Graph;
using circuit::Op;
using circuit::Signal;

std::int64_t number(std::string_view text) {
    std::int64_t result;
    const auto [end, error] = std::from_chars(text.data(), text.data() + text.size(), result);
    if (error != std::errc{} || end != text.data() + text.size()) {
        throw std::runtime_error("invalid cardinality integer");
    }
    return result;
}

Signal literal(int lit) {
    return 2 * static_cast<Signal>(std::abs(lit)) + (lit < 0);
}

class Builder {
public:
    explicit Builder(std::size_t variables) : graph(variables) {}
    Graph graph;

    Signal land(Signal a, Signal b) {
        if (a > b) {
            std::swap(a, b);
        }
        if (a == 0 || (a ^ b) == 1) {
            return 0;
        }
        return (a == 1 || a == b) ? b : gate(Op::conjunction, a, b);
    }

    Signal lor(Signal a, Signal b) {
        return land(a ^ 1, b ^ 1) ^ 1;
    }

    Signal relation(const Constraint& constraint, Encoding method) {
        const auto size = constraint.literals.size();
        const auto k = constraint.bound;
        if (k < 0) {
            return constraint.relation == Relation::at_least;
        }
        if (static_cast<std::uint64_t>(k) > size) {
            return constraint.relation == Relation::at_most;
        }
        const auto relates = constraint.relation;
        const auto threshold = static_cast<std::size_t>(k);
        if ((relates == Relation::at_least && !threshold) ||
            (relates == Relation::at_most && threshold == size)) {
            return 1;
        }
        const auto cutoff = relates == Relation::at_least ? threshold : std::min(size, threshold + 1);
        std::vector<Signal> variables;
        for (const int lit : constraint.literals) {
            variables.push_back(literal(lit));
        }
        std::vector<Signal> unary;
        std::vector<Signal> bits;
        switch (method) {
        case Encoding::sequential:
            unary = dynamic(variables, cutoff, false);
            break;
        case Encoding::totalizer:
            unary = totalize(variables, cutoff);
            break;
        case Encoding::network:
            unary = network(variables);
            break;
        case Encoding::bdd:
            unary = dynamic(variables, cutoff, true);
            break;
        case Encoding::binary:
            bits = count_bits(variables, std::bit_width(size));
            break;
        }
        const auto at_least = [&](std::size_t required) {
            if (!required || required > size) {
                return Signal(required == 0);
            }
            return method == Encoding::binary ? binary_compare(bits, required) : unary.at(required);
        };
        if (relates == Relation::at_least) {
            return at_least(threshold);
        }
        const auto upper = at_least(threshold + 1) ^ 1;
        return relates == Relation::equal ? land(at_least(threshold), upper) : upper;
    }

    Signal weighted(const pb::Constraint& constraint) {
        const auto k = constraint.bound;
        if (k < 0) {
            return constraint.relation == Relation::at_least;
        }
        const auto threshold = std::uint64_t(k);
        if (threshold > constraint.total) {
            return constraint.relation == Relation::at_most;
        }
        const auto bits = weighted_bits(constraint);
        const auto at_least = [&](std::uint64_t required) {
            if (!required || required > constraint.total) {
                return Signal(required == 0);
            }
            return binary_compare(bits, required);
        };
        if (constraint.relation == Relation::at_least) {
            return at_least(threshold);
        }
        const auto upper = at_least(threshold + 1) ^ 1;
        return constraint.relation == Relation::equal ? land(at_least(threshold), upper) : upper;
    }

private:
    std::map<std::tuple<Op, Signal, Signal, Signal>, Signal> hashed_;

    Signal gate(Op op, Signal a, Signal b, Signal c = 0) {
        const auto key = std::tuple{op, a, b, c};
        const auto [it, fresh] = hashed_.try_emplace(key, 0);
        if (fresh) {
            it->second = graph.add(op, a, b, c);
        }
        return it->second;
    }

    Signal lxor(Signal a, Signal b) {
        if (a > b) {
            std::swap(a, b);
        }
        if (a < 2) {
            return a ^ b;
        }
        if (a / 2 == b / 2) {
            return a ^ b;
        }
        return gate(Op::parity, a, b);
    }

    Signal ite(Signal c, Signal high, Signal low) {
        if (c < 2 || high == low) {
            return c == 0 ? low : high;
        }
        if (c & 1) {
            c ^= 1;
            std::swap(high, low);
        }
        return high == 1 && low == 0 ? c : gate(Op::select, c, high, low);
    }

    // Unary prefixes give count >= j. The ordered BDD visits inputs from the far end.
    std::vector<Signal> dynamic(std::span<const Signal> variables, std::size_t cutoff, bool bdd) {
        std::vector<Signal> states(cutoff + 1);
        states[0] = 1;
        for (std::size_t i = 0; i < variables.size(); ++i) {
            const auto bit = bdd ? variables[variables.size() - i - 1] : variables[i];
            for (auto j = std::min(cutoff, i + 1); j > 0; --j) {
                states[j] = bdd ? ite(bit, states[j - 1], states[j])
                                : lor(states[j], land(bit, states[j - 1]));
            }
        }
        return states;
    }

    std::vector<Signal> totalize(std::span<const Signal> vars, std::size_t cutoff) {
        if (vars.size() <= 1) {
            return vars.empty() ? std::vector<Signal>{1} : std::vector<Signal>{1, vars[0]};
        }
        const auto half = vars.size() / 2;
        const auto left = totalize(vars.first(half), cutoff);
        const auto right = totalize(vars.subspan(half), cutoff);
        std::vector<Signal> result(std::min(vars.size(), cutoff) + 1);
        result.front() = 1;
        for (std::size_t need = 1; need < result.size(); ++need) {
            const auto first = need >= right.size() ? need - (right.size() - 1) : 0;
            for (auto i = first; i < left.size() && i <= need; ++i) {
                result[need] = lor(result[need], land(left[i], right[need - i]));
            }
        }
        return result;
    }

    void merge_sorting(std::span<Signal> vars, bool descending) {
        if (vars.size() < 2) {
            return;
        }
        const auto half = vars.size() / 2;
        for (std::size_t i = 0; i < half; ++i) {
            const auto min = land(vars[i], vars[i + half]);
            const auto max = lor(vars[i], vars[i + half]);
            vars[i] = descending ? max : min;
            vars[i + half] = descending ? min : max;
        }
        merge_sorting(vars.first(half), descending);
        merge_sorting(vars.subspan(half), descending);
    }

    void sort(std::span<Signal> vars, bool descending) {
        if (vars.size() < 2) {
            return;
        }
        const auto half = vars.size() / 2;
        sort(vars.first(half), true);
        sort(vars.subspan(half), false);
        merge_sorting(vars, descending);
    }

    std::vector<Signal> network(std::span<const Signal> vars) {
        std::vector<Signal> sorted(vars.begin(), vars.end());
        sorted.resize(std::bit_ceil(vars.size()));
        sort(sorted, true);
        sorted.resize(vars.size());
        sorted.insert(sorted.begin(), 1);
        return sorted;
    }

    std::vector<Signal> count_bits(std::span<const Signal> vars, std::size_t width) {
        if (vars.empty()) {
            return {};
        }
        if (vars.size() == 1) {
            return {vars[0]};
        }
        const auto half = vars.size() / 2;
        const auto left = count_bits(vars.first(half), width);
        const auto right = count_bits(vars.subspan(half), width);
        std::vector<Signal> result;
        Signal carry = 0;
        const auto digits = std::min<std::size_t>(width, std::bit_width(vars.size()));
        for (std::size_t i = 0; i < digits; ++i) {
            const auto a = i < left.size() ? left[i] : 0;
            const auto b = i < right.size() ? right[i] : 0;
            const auto parity = lxor(a, b);
            result.push_back(lxor(parity, carry));
            carry = lor(land(a, b), land(parity, carry));
        }
        return result;
    }

    std::vector<Signal> weighted_bits(const pb::Constraint& constraint) {
        std::vector<std::vector<Signal>> columns(std::bit_width(constraint.total));
        for (const auto term : constraint.terms) {
            for (auto digits = term.weight; digits; digits &= digits - 1) {
                columns[std::countr_zero(digits)].push_back(literal(term.literal));
            }
        }
        std::vector<Signal> result;
        result.reserve(columns.size());
        for (std::size_t index = 0; index < columns.size(); ++index) {
            auto& cells = columns[index];
            const auto pop = [&] {
                const auto bit = cells.back();
                cells.pop_back();
                return bit;
            };
            while (cells.size() >= 2) {
                const auto a = pop();
                const auto b = pop();
                const auto carry = cells.empty() ? Signal(0) : pop();
                const auto pair = lxor(a, b);
                cells.push_back(lxor(pair, carry));
                if (index + 1 < columns.size()) {
                    columns[index + 1].push_back(lor(land(a, b), land(pair, carry)));
                }
            }
            result.push_back(cells.empty() ? 0 : cells.front());
        }
        return result;
    }

    Signal binary_compare(std::span<const Signal> bits, std::uint64_t threshold) {
        Signal at_least = 1;
        for (std::size_t i = 0; i < bits.size(); ++i) {
            at_least = ((threshold >> i) & 1) ? land(bits[i], at_least) : lor(bits[i], at_least);
        }
        return at_least;
    }
};
}  // namespace

System read(std::istream& in) {
    System system{0, {}};
    std::int64_t expected = -1;
    std::string text;
    while (std::getline(in, text)) {
        std::istringstream line(text);
        std::string first, token;
        if (!(line >> first) || first.front() == 'c') {
            continue;
        }
        if (expected < 0) {
            std::string vars, constraints, extra;
            if (first != "p" || !(line >> token >> vars >> constraints) || token != "card" || line >> extra) {
                throw std::runtime_error("expected p card VARIABLES CONSTRAINTS");
            }
            const auto n = number(vars);
            expected = number(constraints);
            if (n < 0 || n >= std::numeric_limits<int>::max() || expected < 0) {
                throw std::runtime_error("invalid cardinality dimensions");
            }
            system.variables = n;
            continue;
        }
        const auto relation = first == "<=" ? Relation::at_most
                            : first == ">=" ? Relation::at_least : Relation::equal;
        if ((first != "<=" && first != ">=" && first != "=") || !(line >> token)) {
            throw std::runtime_error("invalid cardinality constraint");
        }
        Constraint constraint{relation, number(token), {}};
        bool closed = false;
        while (line >> token) {
            const auto lit = number(token);
            const auto n = static_cast<std::int64_t>(system.variables);
            if (closed || lit < -n || lit > n || (lit == 0 && token.front() == '-')) {
                throw std::runtime_error("invalid cardinality literal or trailing tokens");
            }
            if (lit) {
                constraint.literals.push_back(static_cast<int>(lit));
            } else {
                closed = true;
            }
        }
        if (!closed || system.constraints.size() == static_cast<std::uint64_t>(expected)) {
            throw std::runtime_error("missing cardinality terminator or too many constraints");
        }
        system.constraints.push_back(std::move(constraint));
    }
    if (!in.eof() || expected < 0 || system.constraints.size() != static_cast<std::uint64_t>(expected)) {
        throw std::runtime_error("cardinality constraint count mismatch");
    }
    return system;
}

circuit::Graph encode(const System& system, Encoding method, std::span<const int> assumptions) {
    Builder builder(system.variables);
    Signal root = 1;
    for (const auto& constraint : system.constraints) {
        root = builder.land(root, builder.relation(constraint, method));
    }
    for (const auto assumption : assumptions) {
        if (!assumption || static_cast<std::uint64_t>(std::abs(std::int64_t(assumption))) > system.variables) {
            throw std::runtime_error("assumption outside cardinality variables");
        }
        root = builder.land(root, literal(assumption));
    }
    builder.graph.outputs.push_back(root);
    return std::move(builder.graph);
}

}  // namespace cardinality

namespace pb {
circuit::Graph encode(const System& system, std::span<const int> assumptions, const Trace& trace) {
    require_assumptions(system, assumptions);
    cardinality::Builder builder(system.variables);
    circuit::Signal query = trace.contradiction() ? 0 : 1;
    if (query) {
        for (const auto& constraint : system.constraints) {
            query = builder.land(query, builder.weighted(constraint));
        }
        for (const auto assumption : assumptions) {
            query = builder.land(query, cardinality::literal(assumption));
        }
        for (const auto step : trace.steps) {
            auto condition = cardinality::literal(step.literal);
            if (step.other) {
                condition = builder.lor(condition, cardinality::literal(step.other));
            }
            query = builder.land(query, condition);
        }
    }
    builder.graph.outputs.push_back(query);
    return std::move(builder.graph);
}
}  // namespace pb
