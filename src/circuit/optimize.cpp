#include "circuit/circuit.hpp"

#include <cadical.hpp>

#include <algorithm>
#include <cstdlib>
#include <map>
#include <optional>
#include <set>
#include <stdexcept>
#include <tuple>

namespace circuit {
namespace {
using Key = std::pair<Op, std::array<Signal, 3>>;
using TruthKey = std::pair<std::vector<Signal>, std::uint64_t>;

class Builder {
public:
    Builder(std::size_t inputs, Mode mode, Stats& stats)
        : graph(inputs), mode_(mode), stats_(stats) {}

    Signal gate(Op op, Signal a, Signal b, Signal c = 0) {
        if (mode_ == Mode::off) {
            return graph.add(op, a, b, c);
        }
        if (op != Op::select && a > b) {
            std::swap(a, b);
        }
        Signal sign = 0;
        if (mode_ >= Mode::rewrite) {
            switch (op) {
            case Op::conjunction:
                if (!a || (a ^ b) == 1) {
                    return 0;
                }
                if (a == 1 || a == b) {
                    return b;
                }
                if (const auto mux = product_pair(a, b)) {
                    return gate(Op::select, (*mux)[0], (*mux)[1], (*mux)[2]) ^ 1;
                }
                break;
            case Op::parity:
                sign = (a ^ b) & 1;
                a &= ~Signal{1};
                b &= ~Signal{1};
                if (!a || a == b) {
                    return (a == b ? 0 : b) ^ sign;
                }
                break;
            case Op::select:
                if (a < 2) {
                    return a ? b : c;
                }
                if (b == c) {
                    return b;
                }
                if ((b ^ c) == 1) {
                    return gate(Op::parity, a, c);
                }
                if (b == 1) {
                    return gate(Op::conjunction, a ^ 1, c ^ 1) ^ 1;
                }
                if (b == 0) {
                    return gate(Op::conjunction, a ^ 1, c);
                }
                if (c == 1) {
                    return gate(Op::conjunction, a, b ^ 1) ^ 1;
                }
                if (c == 0) {
                    return gate(Op::conjunction, a, b);
                }
                break;
            case Op::input:
                throw std::logic_error("cannot rewrite an input");
            }
        }
        const Key key{op, {a, b, c}};
        if (const auto existing = nodes_.find(key); existing != nodes_.end()) {
            return existing->second ^ sign;
        }
        const auto table = mode_ >= Mode::rewrite ? truth_table(op, key.second) : std::nullopt;
        Signal output;
        if (table) {
            const auto& [leaves, bits] = *table;
            const auto used_bits = mask(leaves.size());
            if (!bits || bits == used_bits) {
                output = bits != 0;
            } else if (const auto equal = truth_.find(*table); equal != truth_.end()) {
                output = equal->second;
            } else {
                std::optional<Signal> replacement;
                for (std::size_t leaf = 0; leaf < leaves.size(); ++leaf) {
                    const auto signal = column(leaf, leaves.size());
                    if (bits == signal || bits == (signal ^ used_bits)) {
                        replacement = leaves[leaf] ^ (bits != signal);
                        break;
                    }
                }
                output = replacement ? *replacement : graph.add(op, a, b, c);
                truth_.emplace(*table, output);
                truth_.emplace(TruthKey{leaves, bits ^ used_bits}, output ^ 1);
                stats_.small_cuts += replacement.has_value();
                nodes_.emplace(key, output);
                return output ^ sign;
            }
            ++stats_.small_cuts;
        } else {
            output = graph.add(op, a, b, c);
        }
        nodes_.emplace(key, output);
        return output ^ sign;
    }

    Graph graph;
private:
    Mode mode_;
    Stats& stats_;
    std::map<Key, Signal> nodes_;
    std::map<TruthKey, Signal> truth_;
    std::size_t cut_work_left_ = 40'000;

    std::optional<std::array<Signal, 3>> product_pair(Signal a, Signal b) const {
        if (!(a & b & 1)) {
            return std::nullopt;
        }
        const auto& left = graph.nodes[a / 2];
        const auto& right = graph.nodes[b / 2];
        if (left.op != Op::conjunction || right.op != Op::conjunction) {
            return std::nullopt;
        }
        for (int i = 0; i < 2; ++i) {
            for (int j = 0; j < 2; ++j) {
                if ((left.args[i] ^ right.args[j]) == 1) {
                    return std::array{left.args[i], left.args[1 - i], right.args[1 - j]};
                }
            }
        }
        return std::nullopt;
    }

    static std::uint64_t mask(std::size_t width) {
        return width == 6 ? ~std::uint64_t{0} : (std::uint64_t{1} << (std::size_t{1} << width)) - 1;
    }

    static std::uint64_t column(std::size_t position, std::size_t width) {
        std::uint64_t bits = 0;
        for (std::size_t i = 0; i < (std::size_t{1} << width); ++i) {
            bits |= std::uint64_t((i >> position) & 1) << i;
        }
        return bits;
    }

    static std::uint64_t evaluate(Op op, std::array<std::uint64_t, 3> values) {
        const auto [a, b, c] = values;
        return op == Op::conjunction ? a & b : op == Op::parity ? a ^ b : (a & b) | (~a & c);
    }

    std::optional<TruthKey> truth_table(Op op, const std::array<Signal, 3>& args) {
        if (!cut_work_left_) {
            return std::nullopt;
        }
        std::set<Signal> seen;
        std::set<Signal> support;
        std::vector<Signal> pending(args.begin(), args.begin() + num_args(op));
        while (!pending.empty() && cut_work_left_ && seen.size() <= 64 && support.size() <= 6) {
            --cut_work_left_;
            const Signal node = pending.back() & ~Signal{1};
            pending.pop_back();
            if (!node || !seen.insert(node).second) {
                continue;
            }
            const auto& gate = graph.nodes[node / 2];
            if (gate.op == Op::input) {
                support.insert(node);
                continue;
            }
            pending.insert(pending.end(), gate.args.begin(), gate.args.begin() + num_args(gate.op));
        }
        if (!pending.empty() || support.size() > 6 || seen.size() > 64) {
            return std::nullopt;
        }
        const std::vector<Signal> leaves(support.begin(), support.end());
        std::map<Signal, std::uint64_t> values{{0, 0}};
        const auto read = [&](Signal lit) { return values.at(lit & ~Signal{1}) ^ ((lit & 1) ? mask(leaves.size()) : 0); };
        for (std::size_t i = 0; i < leaves.size(); ++i) {
            values.emplace(leaves[i], column(i, leaves.size()));
        }
        for (const auto lit : seen) {
            const auto& gate = graph.nodes[lit / 2];
            if (gate.op != Op::input) {
                values.emplace(lit, evaluate(gate.op, {read(gate.args[0]), read(gate.args[1]), read(gate.args[2])}));
            }
        }
        return TruthKey{leaves, evaluate(op, {read(args[0]), read(args[1]), read(args[2])})};
    }
};

Graph rebuild(const Graph& source, std::span<const Signal> equivalences, Mode mode, Stats& stats) {
    Builder builder(source.inputs, mode, stats);
    std::vector<Signal> mapped(source.nodes.size());
    for (std::size_t i = 1; i <= source.inputs; ++i) {
        mapped[i] = 2 * i;
    }
    const auto map = [&](Signal lit) { return mapped[lit / 2] ^ (lit & 1); };
    for (std::size_t i = source.inputs + 1; i < source.nodes.size(); ++i) {
        if (!equivalences.empty() && equivalences[i] / 2 < i) {
            mapped[i] = map(equivalences[i]);
            continue;
        }
        const auto& [op, args] = source.nodes[i];
        mapped[i] = builder.gate(op, map(args[0]), map(args[1]), map(args[2]));
    }
    for (const auto lit : source.outputs) {
        builder.graph.outputs.push_back(map(lit));
    }
    return std::move(builder.graph);
}

Graph compact(const Graph& graph) {
    Graph result(graph.inputs);
    std::vector<bool> live(graph.nodes.size());
    std::vector<Signal> queue = graph.outputs;
    while (!queue.empty()) {
        const auto node = queue.back() / 2;
        queue.pop_back();
        if (live[node]) {
            continue;
        }
        live[node] = true;
        const auto& gate = graph.nodes[node];
        queue.insert(queue.end(), gate.args.begin(), gate.args.begin() + num_args(gate.op));
    }
    std::vector<Signal> mapped(graph.nodes.size());
    for (std::size_t i = 1; i <= graph.inputs; ++i) {
        mapped[i] = 2 * i;
    }
    const auto map = [&](Signal lit) { return mapped[lit / 2] ^ (lit & 1); };
    for (std::size_t index = graph.inputs + 1; index < graph.nodes.size(); ++index) {
        if (live[index]) {
            const auto& [op, args] = graph.nodes[index];
            mapped[index] = result.add(op, map(args[0]), map(args[1]), map(args[2]));
        }
    }
    for (const auto lit : graph.outputs) {
        result.outputs.push_back(map(lit));
    }
    return result;
}

std::vector<Signal> components(const Graph& graph, Stats& stats) {
    // The implication graph contains the binary clauses of the complete gate definitions.
    if (graph.nodes.size() > 250'000) {
        return {};
    }
    const Cnf definition = encode(graph, false);
    const auto size = 2 * graph.nodes.size();
    std::vector<std::vector<Signal>> forward(size), backward(size);
    const auto literal = [](int lit) { return Signal(2 * std::abs(lit) + (lit < 0)); };
    const auto edge = [&](Signal from, Signal to) {
        forward[from].push_back(to);
        backward[to].push_back(from);
    };
    std::size_t start = 0;
    for (std::size_t i = 0; i < definition.literals.size(); ++i) {
        if (!definition.literals[i]) {
            if (i - start == 2) {
                const auto a = literal(definition.literals[start]), b = literal(definition.literals[start + 1]);
                edge(a ^ 1, b);
                edge(b ^ 1, a);
            }
            start = i + 1;
        }
    }
    std::vector<bool> seen(size);
    std::vector<Signal> postorder;
    for (Signal node = 2; node < size; ++node) {
        if (seen[node]) {
            continue;
        }
        std::vector<std::pair<Signal, std::size_t>> stack{{node, 0}};
        seen[node] = true;
        while (!stack.empty()) {
            auto& [at, next] = stack.back();
            if (next == forward[at].size()) {
                postorder.push_back(at);
                stack.pop_back();
                continue;
            }
            const auto to = forward[at][next++];
            if (!seen[to]) {
                seen[to] = true;
                stack.emplace_back(to, 0);
            }
        }
    }
    std::vector<Signal> group(size);
    std::vector<Signal> representative{0};
    for (auto it = postorder.rbegin(); it != postorder.rend(); ++it) {
        if (group[*it]) {
            continue;
        }
        const auto id = static_cast<Signal>(representative.size());
        representative.push_back(*it);
        std::vector<Signal> stack{*it};
        group[*it] = id;
        while (!stack.empty()) {
            const auto at = stack.back();
            stack.pop_back();
            representative[id] = std::min(representative[id], at);
            for (const auto to : backward[at]) {
                if (!group[to]) {
                    group[to] = id;
                    stack.push_back(to);
                }
            }
        }
    }
    std::vector<Signal> aliases(graph.nodes.size());
    for (std::size_t i = graph.inputs + 1; i < graph.nodes.size(); ++i) {
        const auto positive = 2 * i;
        if (group[positive] == group[positive + 1]) {
            throw std::logic_error("functional circuit definitions contain a contradictory SCC");
        }
        aliases[i] = representative[group[positive]];
        stats.equivalences += aliases[i] / 2 < i;
    }
    return aliases;
}

std::vector<Signal> sweep(const Graph& graph, Stats& stats) {
    if (graph.nodes.size() > 250'000) {
        return {};
    }
    std::vector<std::uint64_t> simulation(graph.nodes.size());
    std::uint64_t seed = 0x6a09e667f3bcc909ULL;
    for (std::size_t i = 1; i <= graph.inputs; ++i) {
        seed ^= seed << 13;
        seed ^= seed >> 7;
        seed ^= seed << 17;
        simulation[i] = seed;
    }
    const auto value = [&](Signal lit) { return simulation[lit / 2] ^ ((lit & 1) ? ~std::uint64_t{0} : 0); };
    for (std::size_t i = graph.inputs + 1; i < graph.nodes.size(); ++i) {
        const auto& gate = graph.nodes[i];
        const auto a = value(gate.args[0]), b = value(gate.args[1]), c = value(gate.args[2]);
        simulation[i] = gate.op == Op::conjunction ? a & b : gate.op == Op::parity ? a ^ b : (a & b) | (~a & c);
    }
    CaDiCaL::Solver solver;
    solver.set("quiet", 1);
    bool loaded = false;
    const auto dimacs = [](Signal lit) {
        const int var = lit / 2;
        return lit & 1 ? -var : var;
    };
    const auto satisfiable = [&](Signal a, Signal b) {
        if (!a || !b) {
            return 20;
        }
        if (!loaded) {
            const auto cnf = encode(graph, false);
            solver.resize(cnf.variables);
            for (const int lit : cnf.literals) {
                solver.add(lit);
            }
            loaded = true;
        }
        solver.limit("conflicts", 200);
        if (a > 1) {
            solver.assume(dimacs(a));
        }
        if (b > 1) {
            solver.assume(dimacs(b));
        }
        return solver.solve();
    };
    std::map<std::uint64_t, Signal> signature{{0, 0}};
    std::vector<Signal> aliases(graph.nodes.size());
    for (std::size_t i = 1; i < graph.nodes.size(); ++i) {
        const Signal lit = 2 * i;
        aliases[i] = lit;
        const Signal sign = simulation[i] & 1;
        const auto key = value(lit ^ sign);
        const auto [rep, inserted] = signature.try_emplace(key, lit ^ sign);
        if (inserted || i <= graph.inputs || stats.sweep_candidates == 64) {
            continue;
        }
        const Signal earlier = rep->second ^ sign;
        ++stats.sweep_candidates;
        const int first = satisfiable(lit, earlier ^ 1);
        const int second = first == 20 ? satisfiable(lit ^ 1, earlier) : first;
        if (second == 20) {
            aliases[i] = earlier;
            ++stats.sweep_merges;
        } else if (second == 10) {
            ++stats.sweep_counterexamples;
        } else {
            ++stats.sweep_unknown;
        }
    }
    return aliases;
}
}  // namespace

Graph optimize(const Graph& graph, Mode mode, Stats& stats) {
    stats.source_nodes = graph.nodes.size() - graph.inputs - 1;
    auto result = compact(graph);
    if (mode != Mode::off) {
        result = compact(rebuild(result, {}, mode, stats));
    }
    if (mode >= Mode::rewrite) {
        const auto aliases = components(result, stats);
        if (stats.equivalences) {
            result = compact(rebuild(result, aliases, Mode::hash, stats));
        }
    }
    if (mode == Mode::sweep) {
        const auto aliases = sweep(result, stats);
        if (stats.sweep_merges) {
            result = compact(rebuild(result, aliases, Mode::hash, stats));
        }
    }
    stats.live_nodes = result.nodes.size() - result.inputs - 1;
    for (const auto& gate : result.nodes) {
        stats.xor_nodes += gate.op == Op::parity;
        stats.ite_nodes += gate.op == Op::select;
    }
    return result;
}
}  // namespace circuit
