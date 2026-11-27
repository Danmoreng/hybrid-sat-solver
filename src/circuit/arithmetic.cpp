#include "circuit/arithmetic.hpp"

#include <algorithm>
#include <map>

namespace circuit {
namespace {
using Pair = std::array<Signal, 2>;

Pair pair(Signal a, Signal b) {
    return {std::min(a, b), std::max(a, b)};
}

std::optional<Pair> product(const Graph& graph, Signal lit) {
    const auto& gate = graph.nodes[lit / 2];
    if ((lit & 1) || gate.op != Op::conjunction) {
        return std::nullopt;
    }
    return pair(gate.args[0], gate.args[1]);
}

std::optional<Pair> alternatives(const Graph& graph, Signal lit) {
    const auto gate = product(graph, lit ^ 1);
    if (!gate) {
        return std::nullopt;
    }
    return pair((*gate)[0] ^ 1, (*gate)[1] ^ 1);
}

class Xors {
public:
    explicit Xors(const Graph& graph) : inputs_(graph.nodes.size()) {
        for (std::size_t node = graph.inputs + 1; node < graph.nodes.size(); ++node) {
            const auto signal = static_cast<Signal>(2 * node);
            const auto branches = alternatives(graph, signal ^ 1);
            if (!branches) {
                continue;
            }
            const auto left = product(graph, (*branches)[0]);
            const auto right = product(graph, (*branches)[1]);
            if (!left || !right || (*left)[0] < 2 || ((*left)[0] / 2 == (*left)[1] / 2) ||
                pair((*left)[0] ^ 1, (*left)[1] ^ 1) != *right) {
                continue;
            }
            // The positive gate output is the XOR of the two signed operands.
            inputs_[node] = *left;
            const Signal sign = ((*left)[0] ^ (*left)[1]) & 1;
            outputs_[pair((*left)[0] & ~Signal{1}, (*left)[1] & ~Signal{1})].push_back(signal ^ sign);
        }
    }

    std::optional<Pair> inputs(Signal lit) const {
        auto args = inputs_[lit / 2];
        if (!args[0]) {
            return std::nullopt;
        }
        args[1] ^= lit & 1;
        return args;
    }

    void each(Signal a, Signal b, const auto& emit) const {
        const auto found = outputs_.find(pair(a & ~Signal{1}, b & ~Signal{1}));
        if (found != outputs_.end()) {
            for (const auto lit : found->second) {
                emit(lit ^ ((a ^ b) & 1));
            }
        }
    }

private:
    std::vector<Pair> inputs_;
    std::map<Pair, std::vector<Signal>> outputs_;
};

std::optional<std::vector<CarryStep>> multiply(const Graph& graph, std::size_t width) {
    const Xors xors(graph);
    std::vector<CarryStep> candidates;
    for (std::size_t node = graph.inputs + 1; node < graph.nodes.size(); ++node) {
        const auto signal = static_cast<Signal>(2 * node);
        const auto half = product(graph, signal);
        if (!half) {
            continue;
        }
        const auto [a, b] = *half;
        xors.each(a, b, [&](Signal sum) { candidates.push_back({{a, b, 0}, sum, signal}); });
        const auto terms = alternatives(graph, signal ^ 1);
        const auto first = product(graph, (*terms)[0]);
        const auto second = product(graph, (*terms)[1]);
        if (!first || !second) {
            continue;
        }
        const auto full = [&](Pair ab, Pair pc) {
            for (unsigned i = 0; i < 2; ++i) {
                const auto p = xors.inputs(pc[i]);
                if (!p || (*p != ab && pair((*p)[0] ^ 1, (*p)[1] ^ 1) != ab)) {
                    continue;
                }
                const auto c = pc[1 - i];
                xors.each(pc[i], c, [&](Signal sum) {
                    candidates.push_back({{ab[0], ab[1], c}, sum, signal ^ 1});
                });
            }
        };
        full(*first, *second);
        full(*second, *first);
        if (candidates.size() > 40'000) {
            return std::nullopt;
        }
    }
    // Both outputs in a local identity follow each of its inputs in topological order.
    std::ranges::stable_sort(candidates, std::greater{}, [](const CarryStep& step) {
        return std::min(step.sum / 2, step.carry / 2);
    });
    std::vector<std::uint64_t> weights(2 * graph.nodes.size());
    const auto mask = (std::uint64_t{1} << (2 * width)) - 1;
    for (std::size_t i = 0; i < graph.outputs.size(); ++i) {
        weights[graph.outputs[i]] |= std::uint64_t{1} << i;
    }
    auto used = reduce_weighted(candidates, weights, mask);
    if (weights[1]) {
        return std::nullopt;
    }
    std::vector<std::uint64_t> partials(width * width);
    for (std::size_t signal = 2; signal < weights.size(); ++signal) {
        if (!weights[signal]) {
            continue;
        }
        const auto term = product(graph, static_cast<Signal>(signal));
        if (!term) {
            return std::nullopt;
        }
        const auto [a, b] = *term;
        if (((a | b) & 1) || a < 2 || a > 2 * width || b <= 2 * width || b > 4 * width) {
            return std::nullopt;
        }
        auto& coefficient = partials[(a / 2 - 1) * width + (b / 2 - width - 1)];
        coefficient = (coefficient + weights[signal]) & mask;
    }
    for (std::size_t i = 0; i < width; ++i) {
        for (std::size_t j = 0; j < width; ++j) {
            if (partials[i * width + j] != (std::uint64_t{1} << (i + j))) {
                return std::nullopt;
            }
        }
    }
    return used;
}

struct Interval {
    std::size_t begin = 0, end = 0;
    bool operator==(const Interval&) const = default;
};

Interval combine(Interval a, Interval b) {
    if (a.begin > b.begin) {
        std::swap(a, b);
    }
    return a.end && a.end == b.begin ? Interval{a.begin, b.end} : Interval{};
}

bool adder(const Graph& graph, std::size_t width) {
    const Xors xors(graph);
    std::vector<Interval> propagate(2 * graph.nodes.size()), generate(propagate.size());
    for (std::size_t i = 1; i <= width; ++i) {
        xors.each(static_cast<Signal>(2 * i), static_cast<Signal>(2 * (width + i)), [&](Signal lit) {
            propagate[lit] = {i - 1, i};
        });
    }
    for (std::size_t node = graph.inputs + 1; node < graph.nodes.size(); ++node) {
        const auto signal = static_cast<Signal>(2 * node);
        const auto args = product(graph, signal);
        if (!args) {
            continue;
        }
        const auto [a, b] = *args;
        if (const auto group = combine(propagate[a], propagate[b]); group.end) {
            propagate[signal] = group;
        }
        if (!((a | b) & 1) && a >= 2 && a <= 2 * width && b == a + 2 * width) {
            generate[signal] = {a / 2 - 1, a / 2};
        }
        const auto terms = alternatives(graph, signal ^ 1);
        for (unsigned i = 0; i < 2; ++i) {
            const auto upper = generate[(*terms)[i]];
            const auto tail = product(graph, (*terms)[1 - i]);
            if (!upper.end || !tail) {
                continue;
            }
            for (unsigned j = 0; j < 2; ++j) {
                const auto lower = generate[(*tail)[1 - j]];
                if (lower.end && lower.end == upper.begin && propagate[(*tail)[j]] == upper) {
                    generate[signal ^ 1] = {lower.begin, upper.end};
                }
            }
        }
    }
    if (propagate[graph.outputs[0]] != Interval{0, 1} || generate[graph.outputs.back()] != Interval{0, width}) {
        return false;
    }
    for (std::size_t i = 1; i < width; ++i) {
        const auto args = xors.inputs(graph.outputs[i]);
        if (!args) {
            return false;
        }
        bool valid = false;
        for (unsigned side = 0; side < 2; ++side) {
            for (Signal sign = 0; sign < 2; ++sign) {
                valid |= propagate[(*args)[side] ^ sign] == Interval{i, i + 1} &&
                         generate[(*args)[1 - side] ^ sign] == Interval{0, i};
            }
        }
        if (!valid) {
            return false;
        }
    }
    return true;
}
}  // namespace

std::vector<CarryStep> reduce_weighted(std::span<const CarryStep> candidates, std::span<std::uint64_t> weights,
                                       std::uint64_t mask) {
    std::vector<CarryStep> used;
    for (const auto& step : candidates) {
        const auto weight = weights[step.sum];
        const auto carry_weight = (2 * weight) & mask;
        if (!weight || (step.carry ? weights[step.carry] != carry_weight || step.sum / 2 == step.carry / 2
                                  : carry_weight != 0)) continue;
        weights[step.sum] = 0;
        if (step.carry) weights[step.carry] = 0;
        for (const auto input : step.inputs) weights[input] = (weights[input] + weight) & mask;
        used.push_back(step);
    }
    return used;
}

std::optional<ArithmeticProof> arithmetic_miter(const Graph& left, const Graph& right) {
    if (left.inputs % 2 || left.inputs < 4 || left.inputs > 126 || left.inputs != right.inputs ||
        left.outputs.size() != right.outputs.size() || left.nodes.size() > 12'000 || right.nodes.size() > 12'000) {
        return std::nullopt;
    }
    const auto width = left.inputs / 2;
    if (left.outputs.size() == width + 1 && adder(left, width) && adder(right, width)) {
        return ArithmeticProof{ArithmeticKind::add, width, {}};
    }
    if (width <= 16 && left.outputs.size() == 2 * width) {
        auto first = multiply(left, width);
        if (first) {
            if (auto second = multiply(right, width)) {
                return ArithmeticProof{ArithmeticKind::multiply, width, {std::move(*first), std::move(*second)}};
            }
        }
    }
    return std::nullopt;
}
}  // namespace circuit
