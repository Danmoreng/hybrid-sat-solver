#include "circuit/recover.hpp"

#include <algorithm>
#include <cstdlib>
#include <unordered_map>

namespace circuit {
namespace {
using Triple = std::array<int, 3>;
using PairCounts = std::unordered_map<std::uint64_t, unsigned>;

// Signed literals and multisets make recognition independent of DIMACS ordering.
std::uint64_t key(int a, int b) {
    if (a > b) std::swap(a, b);
    return (std::uint64_t(static_cast<std::uint32_t>(a)) << 32) | static_cast<std::uint32_t>(b);
}

struct Encoding {
    PairCounts pairs;
    std::vector<Triple> triples;
    std::vector<int> units;
};

bool collect(const Cnf& formula, Encoding& encoding) {
    std::size_t start = 0, binaries = 0;
    for (std::size_t i = 0; i < formula.literals.size(); ++i) {
        if (formula.literals[i]) continue;
        const auto clause = std::span(formula.literals).subspan(start, i - start);
        start = i + 1;
        switch (clause.size()) {
        case 1:
            encoding.units.push_back(clause[0]);
            break;
        case 2:
            ++encoding.pairs[key(clause[0], clause[1])];
            ++binaries;
            break;
        case 3:
            if (std::abs(clause[0]) == std::abs(clause[1]) || std::abs(clause[0]) == std::abs(clause[2]) ||
                std::abs(clause[1]) == std::abs(clause[2])) return false;
            encoding.triples.push_back({clause[0], clause[1], clause[2]});
            break;
        default:
            return false;
        }
    }
    const auto gates = encoding.triples.size();
    const auto variables = static_cast<std::size_t>(formula.variables);
    return gates && gates < variables && variables - gates <= 17 && binaries == 2 * gates && !encoding.units.empty();
}

struct Definition { int out = 0, left = 0, right = 0; };

// For o = (a AND b) the three clauses are (o,-a,-b), (-o,a), (-o,b).
// Only commit forced orientations. Ambiguous or incomplete covers go to CDCL.
bool orient(Encoding& encoding, std::vector<Definition>& drivers) {
    auto& pending = encoding.triples;
    for (unsigned pass = 0; pass < 16 && !pending.empty(); ++pass) {
        const auto before = pending.size();
        std::erase_if(pending, [&](const Triple& clause) {
            Definition choice;
            for (unsigned j = 0; j < 3; ++j) {
                const int out = clause[j], a = -clause[(j + 1) % 3], b = -clause[(j + 2) % 3];
                if (drivers[std::abs(out)].out) continue;
                auto left = encoding.pairs.find(key(-out, a)), right = encoding.pairs.find(key(-out, b));
                if (left == encoding.pairs.end() || right == encoding.pairs.end() || !left->second || !right->second)
                    continue;
                if (choice.out) return false;
                choice = {out, a, b};
            }
            if (!choice.out) return false;
            drivers[std::abs(choice.out)] = choice;
            --encoding.pairs.at(key(-choice.out, choice.left));
            --encoding.pairs.at(key(-choice.out, choice.right));
            return true;
        });
        if (pending.size() == before) break;
    }
    return pending.empty();
}

struct Recovered {
    Graph graph;
    std::vector<Signal> variables;  // signal giving each original variable's positive value
};

std::optional<Recovered> order(const std::vector<Definition>& drivers, const std::vector<int>& units) {
    const auto size = drivers.size();
    std::vector<std::vector<int>> uses(size);
    std::vector<unsigned char> waiting(size);
    std::vector<int> ready;
    for (std::size_t var = 1; var < size; ++var) {
        const auto& def = drivers[var];
        if (def.out) {
            uses[std::abs(def.left)].push_back(var);
            uses[std::abs(def.right)].push_back(var);
            waiting[var] = 2;
        } else {
            ready.push_back(var);
        }
    }
    Recovered net{Graph(ready.size()), std::vector<Signal>(size)};
    const auto signal = [&](int lit) { return net.variables[std::abs(lit)] ^ (lit < 0); };
    for (std::size_t i = 0; i < ready.size(); ++i) {
        const int var = ready[i];
        const auto& def = drivers[var];
        net.variables[var] = def.out
            ? net.graph.add(Op::conjunction, signal(def.left), signal(def.right)) ^ (def.out < 0)
            : static_cast<Signal>(2 * (i + 1));
        for (const int next : uses[var]) {
            if (!--waiting[next]) ready.push_back(next);
        }
    }
    if (ready.size() + 1 != size) return std::nullopt;
    auto root = signal(units.front());
    for (std::size_t i = 1; i < units.size(); ++i)
        root = net.graph.add(Op::conjunction, root, signal(units[i]));
    net.graph.outputs.push_back(root);
    return net;
}

std::optional<std::vector<int>> lift(const Cnf& formula, const Recovered& net, const std::vector<int>& inputs) {
    std::vector<unsigned char> values(net.graph.nodes.size());
    for (std::size_t i = 0; i < inputs.size(); ++i) values[i + 1] = inputs[i] > 0;
    const auto read = [&](Signal pin) { return values[pin / 2] ^ (pin & 1); };
    for (std::size_t i = inputs.size() + 1; i < values.size(); ++i) {
        const auto& args = net.graph.nodes[i].args;
        values[i] = read(args[0]) & read(args[1]);
    }
    std::vector<int> model;
    for (int i = 1; i <= formula.variables; ++i) model.push_back(read(net.variables[i]) ? i : -i);
    bool satisfied = false;
    for (int lit : formula.literals) {
        if (lit) satisfied |= model[std::abs(lit) - 1] == lit;
        else {
            if (!satisfied) return std::nullopt;
            satisfied = false;
        }
    }
    return model;
}
}  // namespace

std::optional<std::vector<int>> recover_witness(const Cnf& formula, Recovery mode, RecoveryStats& stats) {
    const auto vars = static_cast<std::size_t>(formula.variables);
    const auto tokens = formula.literals.size();
    if (mode == Recovery::off || vars > 32'768 || tokens > 350'000 || (vars > 17 && tokens < 10 * (vars - 17)))
        return std::nullopt;
    Encoding encoding;
    if (!collect(formula, encoding)) return std::nullopt;
    const auto gates = encoding.triples.size();
    std::vector<Definition> drivers(vars + 1);
    if (!orient(encoding, drivers)) return std::nullopt;
    auto net = order(drivers, encoding.units);
    if (!net) return std::nullopt;
    stats.gates = gates;
    stats.inputs = net->graph.inputs;
    const auto model = packed_witness(net->graph, {}, stats.batches, mode == Recovery::wide);
    return model ? lift(formula, *net, *model) : std::nullopt;
}
}  // namespace circuit
