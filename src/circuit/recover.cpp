#include "circuit/recover.hpp"
#include "algebra/xor.hpp"
#include "circuit/arithmetic.hpp"
#include "drat.hpp"

#include <algorithm>
#include <bit>
#include <chrono>
#include <cstdlib>
#include <fstream>
#include <map>
#include <numeric>
#include <sstream>
#include <stdexcept>
#include <tuple>
#include <unordered_map>
#include <unordered_set>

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

bool collect(const Cnf& formula, Encoding& encoding, bool partial = false) {
    std::size_t start = 0, binaries = 0;
    if (partial) {
        encoding.pairs.reserve(2 * formula.variables);
        encoding.triples.reserve(formula.variables);
    }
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
                std::abs(clause[1]) == std::abs(clause[2])) {
                if (!partial) return false;
                break;
            }
            encoding.triples.push_back({clause[0], clause[1], clause[2]});
            break;
        default:
            if (!partial) return false;
            break;
        }
    }
    const auto gates = encoding.triples.size();
    const auto variables = static_cast<std::size_t>(formula.variables);
    if (partial) {
        return gates >= 2 && binaries >= 4;
    }
    return gates && gates < variables && variables - gates <= 17 && binaries == 2 * gates && !encoding.units.empty();
}

struct Definition {
    int out = 0, left = 0, right = 0, third = 0;
    Op op = Op::conjunction;
    bool majority = false;

    std::array<int, 3> pins() const { return {left, right, third}; }
};

// For o = (a AND b) the three clauses are (o,-a,-b), (-o,a), (-o,b).
// Only commit forced orientations. Ambiguous or incomplete covers go to CDCL.
bool orient(Encoding& encoding, std::vector<Definition>& drivers, bool partial = false, bool ascending = false) {
    auto& pending = encoding.triples;
    for (unsigned pass = 0; pass < 16 && !pending.empty(); ++pass) {
        const auto before = pending.size();
        std::erase_if(pending, [&](const Triple& clause) {
            Definition choice;
            for (unsigned j = 0; j < 3; ++j) {
                const int out = clause[j], a = -clause[(j + 1) % 3], b = -clause[(j + 2) % 3];
                if (drivers[std::abs(out)].out) continue;
                if (ascending && std::abs(out) <= std::max(std::abs(a), std::abs(b))) continue;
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
    return partial || pending.empty();
}

struct Recovered {
    Graph graph;
    std::vector<Signal> variables;  // signal giving each original variable's positive value
    std::vector<int> inputs;
    std::vector<RecoveredTernary> ternary;
};

std::vector<int> ordered_variables(const std::vector<Definition>& drivers) {
    const auto size = drivers.size();
    std::vector<std::vector<int>> uses(size);
    std::vector<unsigned char> waiting(size);
    std::vector<int> ready;
    for (std::size_t var = 1; var < size; ++var) {
        const auto& def = drivers[var];
        if (def.out) {
            for (const int pin : def.pins()) {
                if (pin) {
                    uses[std::abs(pin)].push_back(var);
                    ++waiting[var];
                }
            }
        } else {
            ready.push_back(var);
        }
    }
    for (std::size_t i = 0; i < ready.size(); ++i) {
        const int var = ready[i];
        for (const int next : uses[var]) {
            if (!--waiting[next]) ready.push_back(next);
        }
    }
    return ready;
}

std::optional<Recovered> order(const std::vector<Definition>& drivers, const std::vector<int>& units,
                               PackedFusion fusion = PackedFusion::off) {
    const auto ready = ordered_variables(drivers);
    if (ready.size() + 1 != drivers.size()) return std::nullopt;
    const auto first_gate = std::ranges::find_if(ready, [&](int var) { return drivers[var].out; });
    Recovered net{Graph(static_cast<std::size_t>(first_gate - ready.begin())),
                  std::vector<Signal>(drivers.size()), {ready.begin(), first_gate}, {}};
    const auto signal = [&](int lit) { return net.variables[std::abs(lit)] ^ (lit < 0); };
    for (std::size_t i = 0; i < ready.size(); ++i) {
        const int var = ready[i];
        const auto& def = drivers[var];
        if (!def.out) {
            net.variables[var] = static_cast<Signal>(2 * (i + 1));
            continue;
        }
        const auto a = signal(def.left);
        const auto b = signal(def.right), c = signal(def.third);
        Signal result;
        if (def.majority) {
            const auto both = net.graph.add(Op::conjunction, b, c);
            const auto either = net.graph.add(Op::conjunction, b ^ 1, c ^ 1) ^ 1;
            result = net.graph.add(Op::select, a, either, both);
            if (fusion == PackedFusion::majority || fusion == PackedFusion::both) {
                net.ternary.push_back({result, {a, b, c}, PackedFusion::majority});
            }
        } else if (def.op == Op::parity && def.third) {
            const auto pair = net.graph.add(Op::parity, a, b);
            result = net.graph.add(Op::parity, pair, c);
            if (fusion == PackedFusion::parity3 || fusion == PackedFusion::both) {
                net.ternary.push_back({result, {a, b, c}, PackedFusion::parity3});
            }
        } else {
            result = net.graph.add(def.op, a, b, c);
        }
        net.variables[var] = result ^ (def.out < 0);
    }
    auto root = signal(units.front());
    for (std::size_t i = 1; i < units.size(); ++i)
        root = net.graph.add(Op::conjunction, root, signal(units[i]));
    net.graph.outputs.push_back(root);
    return net;
}

std::optional<std::vector<int>> lift(const Cnf& formula, const Recovered& net, const std::vector<int>& inputs,
                                     RecoveryPhases* phases = nullptr) {
    using Clock = std::chrono::steady_clock;
    const auto begin = phases ? Clock::now() : Clock::time_point{};
    std::vector<unsigned char> values(net.graph.nodes.size());
    for (std::size_t i = 0; i < inputs.size(); ++i) values[i + 1] = inputs[i] > 0;
    const auto read = [&](Signal pin) { return values[pin / 2] ^ (pin & 1); };
    for (std::size_t i = inputs.size() + 1; i < values.size(); ++i) {
        const auto& [op, args] = net.graph.nodes[i];
        values[i] = static_cast<unsigned char>(evaluate_gate(op, read(args[0]), read(args[1]), read(args[2])));
    }
    std::vector<int> model;
    for (int i = 1; i <= formula.variables; ++i) model.push_back(read(net.variables[i]) ? i : -i);
    const auto checking = phases ? Clock::now() : Clock::time_point{};
    const bool valid = satisfies_cnf(formula, model);
    if (phases) {
        phases->lift_us = std::chrono::duration_cast<std::chrono::microseconds>(checking - begin).count();
        phases->validate_us = std::chrono::duration_cast<std::chrono::microseconds>(Clock::now() - checking).count();
    }
    return valid ? std::optional(std::move(model)) : std::nullopt;
}

void clauses(const Cnf& formula, const auto& visit) {
    std::size_t begin = 0;
    for (std::size_t end = 0; end < formula.literals.size(); ++end) {
        if (!formula.literals[end]) {
            visit(std::span(formula.literals).subspan(begin, end - begin));
            begin = end + 1;
        }
    }
}

int representative(std::span<const int> aliases, int lit) {
    return lit > 0 ? aliases[lit] : -aliases[-lit];
}

void proof_step(std::string& target, std::span<const int> clause, bool deletion = false) {
    drat_step(clause, deletion, [&](char byte) { target.push_back(byte); });
}

void equivalence(std::string& target, int a, int b, bool deletion = false) {
    const std::array forward{-a, b}, reverse{a, -b};
    proof_step(target, forward, deletion);
    proof_step(target, reverse, deletion);
}

struct TripleHash {
    std::size_t operator()(const Triple& row) const {
        return key(row[0], row[1]) ^ (std::uint64_t(row[2]) * 0x9e3779b97f4a7c15ULL);
    }
};

Triple sorted_clause(int a, int b = 0, int c = 0) {
    Triple row{a, b, c};
    std::ranges::sort(row);
    return row;
}

class DriverScan {
public:
    DriverScan(std::vector<Definition>& drivers, bool ascending, bool defer_cycles = false)
        : drivers_(drivers), visited_(drivers.size()), ascending_(ascending || defer_cycles) {}

    bool add(Definition def) {
        const auto variable = std::abs(def.out);
        if (drivers_[variable].out || !remaining_) {
            return false;
        }
        if (ascending_) {
            // Both recognizers require each input to precede its output.
            drivers_[variable] = def;
            return true;
        }
        ++epoch_;
        pending_.clear();
        for (const int pin : def.pins()) {
            if (pin) pending_.push_back(std::abs(pin));
        }
        while (!pending_.empty()) {
            const auto pin = pending_.back();
            pending_.pop_back();
            if (pin == variable) return false;
            if (visited_[pin] == epoch_) continue;
            if (!remaining_) return false;
            --remaining_;
            visited_[pin] = epoch_;
            for (const int operand : drivers_[pin].pins()) {
                if (operand) pending_.push_back(std::abs(operand));
            }
        }
        drivers_[variable] = def;
        return true;
    }

private:
    std::vector<Definition>& drivers_;
    std::vector<unsigned> visited_;
    std::vector<int> pending_;
    bool ascending_;
    unsigned epoch_ = 0;
    std::size_t remaining_ = 300'000;
};

using TripleIndex = std::unordered_set<Triple, TripleHash>;

TripleIndex index_triples(std::span<const Triple> rows, bool reserve = false) {
    TripleIndex clauses;
    if (reserve) clauses.reserve(rows.size());
    for (const auto [a, b, c] : rows) {
        clauses.insert(sorted_clause(a, b, c));
    }
    return clauses;
}

using MuxHalves = std::map<std::pair<int, int>, std::array<std::vector<int>, 2>>;

void find_mux_halves(const auto& clauses, const Triple& row, MuxHalves& halves) {
    for (std::size_t fixed = 0; fixed < row.size(); ++fixed) {
        const int selector = row[fixed], a = row[(fixed + 1) % 3], b = row[(fixed + 2) % 3];
        const auto mirror = sorted_clause(selector, -a, -b);
        if (row >= mirror || !clauses.contains(mirror)) {
            continue;
        }
        // Complete parity tables provide both half pairs on the same
        // variables. Leave those clauses for the parity recognizer.
        if ((clauses.contains(sorted_clause(-selector, -a, b)) &&
             clauses.contains(sorted_clause(-selector, a, -b))) ||
            (clauses.contains(sorted_clause(-selector, a, b)) &&
             clauses.contains(sorted_clause(-selector, -a, -b)))) {
            continue;
        }
        const auto half = [&](int out, int partner) {
            auto& branch = halves[{std::abs(selector), std::abs(out)}][selector > 0];
            if (branch.size() < 8) {
                branch.push_back(out > 0 ? -partner : partner);
            }
        };
        half(a, b);
        half(b, a);
    }
}

void orient_mux_halves(const MuxHalves& halves, DriverScan& scan, bool ascending) {
    for (const auto& [roles, branches] : halves) {
        const auto [selector, out] = roles;
        bool selected = false;
        for (const int yes : branches[0]) {
            for (const int no : branches[1]) {
                const auto pin_max = std::max({selector, std::abs(yes), std::abs(no)});
                if (std::abs(yes) != std::abs(no) && (!ascending || pin_max < out) &&
                    scan.add({out, selector, yes, no, Op::select})) {
                    selected = true;
                    break;
                }
            }
            if (selected) break;
        }
    }
}

void mux_definitions(const TripleIndex& clauses, DriverScan& scan, bool ascending) {
    MuxHalves halves;
    for (const auto& row : clauses) find_mux_halves(clauses, row, halves);
    orient_mux_halves(halves, scan, ascending);
}

void xor_definitions(const Cnf& formula, std::span<const int> units, std::vector<Definition>& drivers,
                     DriverScan& scan, bool ascending) {
    const auto equations = parity::extract(formula);
    std::vector<int> usage(drivers.size()), occurrences(drivers.size());
    std::vector<bool> pinned(drivers.size());
    for (const int lit : units) pinned[std::abs(lit)] = true;
    for (const auto& def : drivers) {
        for (const int lit : def.pins()) {
            if (lit) ++usage[std::abs(lit)];
        }
    }
    for (const auto& eq : equations) {
        if (eq.vars.size() == 3) {
            for (const int var : eq.vars) ++occurrences[var];
        }
    }
    for (const auto& eq : equations) {
        if (eq.vars.size() != 3) continue;
        if (ascending) {
            const int out = eq.vars.back();
            scan.add({eq.rhs ? -out : out, eq.vars[0], eq.vars[1], 0, Op::parity});
            continue;
        }
        auto choices = eq.vars;
        std::ranges::sort(choices, std::greater{}, [&](int candidate) {
            return std::tuple{bool(pinned[candidate]), -occurrences[candidate], usage[candidate], candidate};
        });
        for (std::size_t i = 0; i < choices.size(); ++i) {
            const int out = choices[i], a = choices[(i + 1) % 3], b = choices[(i + 2) % 3];
            if (scan.add({eq.rhs ? -out : out, a, b, 0, Op::parity})) {
                ++usage[a];
                ++usage[b];
                for (const int var : eq.vars) --occurrences[var];
                break;
            }
        }
    }
}

void measure_cover(const Cnf& formula, const std::vector<Definition>& drivers, RecoveryStats& stats) {
    std::unordered_set<Triple, TripleHash> definitions;
    for (const auto& [out, a, b, c, op, majority] : drivers) {
        if (!out) continue;
        ++stats.gates;
        if (op == Op::conjunction) {
            definitions.insert(sorted_clause(-out, a));
            definitions.insert(sorted_clause(-out, b));
            definitions.insert(sorted_clause(out, -a, -b));
        } else if (op == Op::parity) {
            ++stats.xor_gates;
            for (unsigned mask = 1; mask < 8; ++mask) {
                if (!(std::popcount(mask) % 2)) continue;
                definitions.insert(sorted_clause(mask & 1 ? -out : out, mask & 2 ? -a : a, mask & 4 ? -b : b));
            }
        } else {
            ++stats.mux_gates;
            definitions.insert(sorted_clause(-a, -b, out));
            definitions.insert(sorted_clause(-a, b, -out));
            definitions.insert(sorted_clause(a, -c, out));
            definitions.insert(sorted_clause(a, c, -out));
        }
    }
    clauses(formula, [&](std::span<const int> row) {
        ++stats.total;
        if (row.size() == 1 || (row.size() >= 2 && row.size() <= 3 &&
                definitions.contains(sorted_clause(row[0], row[1], row.size() == 3 ? row[2] : 0)))) {
            ++stats.covered;
        }
    });
}

void cone_phases(const Recovered& net, std::span<const int> units, RecoveryStats& stats, std::vector<int>& phases) {
    const auto& graph = net.graph;
    const auto original_pin = [&](int literal) { return net.variables[std::abs(literal)] ^ (literal < 0); };
    std::vector<unsigned> visited(graph.nodes.size());
    std::vector<Signal> best, stack, chosen;
    Signal best_root = 0;
    std::size_t best_inputs = 0, budget = 60'000;
    unsigned epoch = 0;
    for (const int lit : units.first(std::min<std::size_t>(units.size(), 24))) {
        ++epoch;
        const Signal root = original_pin(lit);
        if (root / 2 <= graph.inputs) continue;
        stack.assign(1, root / 2);
        chosen.clear();
        std::size_t inputs = 0;
        while (!stack.empty() && inputs <= 17 && budget) {
            const auto node = stack.back();
            stack.pop_back();
            if (visited[node] == epoch) continue;
            visited[node] = epoch;
            --budget;
            chosen.push_back(node);
            const auto& gate = graph.nodes[node];
            if (gate.op == Op::input) {
                ++inputs;
            } else {
                for (std::size_t i = 0; i < num_args(gate.op); ++i) {
                    stack.push_back(gate.args[i] / 2);
                }
            }
        }
        if (stack.empty() && inputs <= 17 && chosen.size() >= 8 && chosen.size() > best.size()) {
            best = chosen;
            best_root = root;
            best_inputs = inputs;
        }
    }
    if (!best_root) return;
    std::ranges::sort(best);
    Graph cone(best_inputs);
    std::vector<Signal> aliases(graph.nodes.size());
    const auto map = [&](Signal signal) { return aliases[signal / 2] ^ (signal & 1); };
    for (std::size_t i = 0; i < best.size(); ++i) {
        const auto node = best[i];
        const auto& [op, pins] = graph.nodes[node];
        aliases[node] = i < best_inputs ? static_cast<Signal>(2 * (i + 1))
                                       : cone.add(op, map(pins[0]), map(pins[1]), map(pins[2]));
    }
    cone.outputs.push_back(map(best_root));
    if (const auto answer = packed_witness(cone, {}, stats.batches, true)) {
        for (std::size_t i = 0; i < answer->size(); ++i) {
            const int variable = net.inputs[best[i] - 1];
            phases.push_back((*answer)[i] > 0 ? variable : -variable);
        }
    }
}

void choose_input_cubes(const Recovered& net, RecoveryStats& stats) {
    if (stats.inputs < 8 || stats.inputs > 17 ||
        stats.batches != ((std::size_t{1} << stats.inputs) + 63) / 64) {
        return;
    }
    std::vector<std::array<std::size_t, 2>> use(stats.inputs);
    for (const auto& gate : net.graph.nodes) {
        for (std::size_t i = 0; i < num_args(gate.op); ++i) {
            const auto input = gate.args[i] / 2;
            if (input && input <= stats.inputs) {
                ++use[input - 1][gate.args[i] & 1];
            }
        }
    }
    std::vector<std::size_t> order(stats.inputs);
    std::iota(order.begin(), order.end(), 0);
    std::ranges::stable_sort(order, std::greater{}, [&](std::size_t i) {
        const auto [positive, negative] = use[i];
        return std::pair{std::min(positive, negative), positive + negative};
    });
    stats.cube_inputs = {net.inputs[order[0]], net.inputs[order[1]]};
}

std::optional<std::vector<int>> recover_mixed(const Cnf& formula, Recovery mode, RecoveryStats& stats,
                                               std::vector<int>* phases, bool choose_cubes) {
    if (formula.variables > 8192 || formula.literals.size() > 120'000) {
        return std::nullopt;
    }
    Encoding encoding;
    collect(formula, encoding, true);
    if (encoding.units.empty() || encoding.triples.empty()) return std::nullopt;
    auto rows = encoding.triples;
    std::vector<Definition> drivers(formula.variables + 1);
    orient(encoding, drivers, true);
    std::size_t count = 0, same_order = 0;
    for (const auto& def : drivers) {
        if (def.out) {
            ++count;
            same_order += std::abs(def.out) > std::max(std::abs(def.left), std::abs(def.right));
        }
    }
    const bool ascending = count >= 4 && 20 * same_order >= 19 * count;
    if (ascending && same_order != count) {
        std::ranges::fill(drivers, Definition{});
        encoding = {};
        collect(formula, encoding, true);
        orient(encoding, drivers, true, true);
    }
    DriverScan scan(drivers, ascending);
    if (mode >= Recovery::mux_gates) {
        mux_definitions(index_triples(rows), scan, ascending);
    }
    xor_definitions(formula, encoding.units, drivers, scan, ascending);
    measure_cover(formula, drivers, stats);
    auto net = order(drivers, encoding.units);
    if (!net) return std::nullopt;
    stats.inputs = net->graph.inputs;
    if (stats.covered == stats.total && stats.inputs <= 17) {
        if (const auto model = packed_witness(net->graph, {}, stats.batches, true)) {
            return lift(formula, *net, *model);
        }
        if (choose_cubes) choose_input_cubes(*net, stats);
        return std::nullopt;
    }
    if (mode == Recovery::cone && phases) {
        cone_phases(*net, encoding.units, stats, *phases);
    }
    return std::nullopt;
}

using Quad = std::array<int, 4>;

struct QuadHash {
    std::size_t operator()(const Quad& row) const {
        return key(row[0], row[1]) ^ (key(row[2], row[3]) * 0x9e3779b97f4a7c15ULL);
    }
};

using ClauseIndex = std::unordered_map<Quad, std::uint16_t, QuadHash>;

Quad clause_pattern(std::span<const int> row, unsigned& mask) {
    Quad key{};
    mask = 0;
    if (row.size() > key.size()) return key;
    for (std::size_t i = 0; i < row.size(); ++i) {
        auto j = i;
        while (j && std::abs(row[i]) < std::abs(key[j - 1])) {
            key[j] = key[j - 1];
            --j;
        }
        key[j] = row[i];
    }
    for (std::size_t i = 0; i < row.size(); ++i) {
        if (i && std::abs(key[i]) == key[i - 1]) return {};
        mask |= unsigned(key[i] < 0) << i;
        key[i] = std::abs(key[i]);
    }
    return key;
}

class SharedSupports {
    struct Support {
        Quad key{};
        std::uint16_t observed = 0, covered = 0;
    };

public:
    explicit SharedSupports(const Cnf& formula)
        : slots_(std::bit_ceil(std::max<std::size_t>(64, formula.literals.size() / 6))) {
        clauses(formula, [&](std::span<const int> row) {
            if (row.size() < 2 || row.size() > 4) return;
            unsigned mask;
            const auto key = clause_pattern(row, mask);
            if (!key[0]) return;
            if (2 * used_ >= slots_.size()) grow();
            auto& support = position(key);
            if (!support.key[0]) {
                support.key = key;
                ++used_;
            }
            support.observed |= std::uint16_t{1} << mask;
        });
    }

    bool cover(const Quad& key, unsigned mask) {
        auto& support = position(key);
        if (!support.key[0]) return false;
        const auto bit = std::uint16_t{1} << mask;
        support.covered |= bit;
        return (support.observed & bit) != 0;
    }

    bool covered(const Quad& key, unsigned mask) const {
        const auto& support = position(key);
        return (support.covered & (1U << mask)) != 0;
    }

    void for_each_parity_support(auto visit) const {
        for (const auto& support : slots_) {
            if (support.key[2]) visit(support.key, support.observed);
        }
    }

private:
    std::size_t locate(const Quad& key) const {
        std::uint64_t hash = QuadHash{}(key);
        hash = (hash ^ (hash >> 30)) * 0xbf58476d1ce4e5b9ULL;
        hash = (hash ^ (hash >> 27)) * 0x94d049bb133111ebULL;
        const auto mask = slots_.size() - 1;
        auto slot = static_cast<std::size_t>(hash ^ (hash >> 31)) & mask;
        while (slots_[slot].key[0] && slots_[slot].key != key) slot = (slot + 1) & mask;
        return slot;
    }

    Support& position(const Quad& key) { return slots_[locate(key)]; }
    const Support& position(const Quad& key) const { return slots_[locate(key)]; }

    void grow() {
        std::vector<Support> next(2 * slots_.size());
        next.swap(slots_);
        for (const auto& support : next) {
            if (support.key[0]) position(support.key) = support;
        }
    }

    std::vector<Support> slots_;
    std::size_t used_ = 0;
};

std::vector<parity::Equation> packed_equations(const Cnf& formula, const SharedSupports* shared) {
    std::vector<parity::Equation> rows;
    rows.reserve(formula.variables);
    const auto append = [&](const Quad& vars, std::uint16_t present) {
        constexpr std::uint16_t odd_masks = 0x6996;
        const auto width = vars.back() ? 4 : 3;
        const unsigned valid = width == 4 ? 0xffff : 0xff;
        const unsigned odd = odd_masks & valid, even = valid ^ odd;
        for (const bool rhs : {false, true}) {
            const auto forbidden = rhs ? even : odd;
            if ((present & forbidden) == forbidden) {
                rows.push_back({{vars.begin(), vars.begin() + width}, rhs, {}});
            }
        }
    };
    if (shared) {
        shared->for_each_parity_support(append);
    } else {
        ClauseIndex masks;
        masks.reserve(formula.variables);
        clauses(formula, [&](std::span<const int> row) {
            if (row.size() < 3 || row.size() > 4) return;
            unsigned mask;
            const auto key = clause_pattern(row, mask);
            if (key[0]) masks[key] |= std::uint16_t{1} << mask;
        });
        for (const auto& [vars, present] : masks) append(vars, present);
    }
    std::ranges::sort(rows, [](const auto& lhs, const auto& rhs) {
        return std::tie(lhs.vars, lhs.rhs) < std::tie(rhs.vars, rhs.rhs);
    });
    return rows;
}

using MajorityPairs = std::vector<std::vector<std::pair<int, int>>>;

void find_majority_pairs(const auto& index, const Triple& row, const std::vector<Definition>& drivers,
                         bool ascending, MajorityPairs& pairs) {
    if (!index.contains({-row[2], -row[1], -row[0]})) return;
    for (int i = 0; i < 3; ++i) {
        const int out = -row[i], a = row[(i + 1) % 3], b = row[(i + 2) % 3];
        if (out > 0 && !drivers[out].out && (!ascending || out > std::max(std::abs(a), std::abs(b)))) {
            pairs[out].emplace_back(std::min(a, b), std::max(a, b));
        }
    }
}

void orient_majorities(MajorityPairs& pairs, std::vector<Definition>& drivers, RecoveryStats& stats,
                       std::vector<Definition>* alternatives = nullptr) {
    using Pair = std::pair<int, int>;
    for (std::size_t out = 1; out < drivers.size(); ++out) {
        auto& candidates = pairs[out];
        if (candidates.size() < 3 || candidates.size() > 64) continue;
        std::ranges::sort(candidates);
        Definition choice;
        bool conflict = false;
        for (std::size_t i = 0; i < candidates.size(); ++i) {
            const auto [a, b] = candidates[i];
            for (std::size_t j = i + 1; j < candidates.size() && candidates[j].first == a; ++j) {
                const int c = candidates[j].second;
                if (!std::ranges::binary_search(candidates, Pair{b, c})) continue;
                const Definition candidate{static_cast<int>(out), a, b, c, Op::select, true};
                if (choice.out) {
                    if (alternatives && alternatives->size() <= 4) {
                        if (!conflict) alternatives->push_back(choice);
                        alternatives->push_back(candidate);
                    }
                    conflict = true;
                }
                choice = candidate;
            }
        }
        stats.driver_conflicts += conflict;
        if (!conflict && choice.out) {
            drivers[out] = choice;
            ++stats.majority_gates;
        }
    }
}

void majority_definitions(const TripleIndex& index, std::vector<Definition>& drivers, bool ascending,
                          RecoveryStats& stats) {
    MajorityPairs pairs(drivers.size());
    for (const auto& row : index) find_majority_pairs(index, row, drivers, ascending, pairs);
    orient_majorities(pairs, drivers, stats);
}

// Only used by large recovery, where literals are bounded by 150,000.
class CompactTriples {
public:
    explicit CompactTriples(std::span<const Triple> rows)
        : slots_(std::bit_ceil(2 * rows.size())), mask_(slots_.size() - 1) {
        for (const auto& row : rows) {
            const auto key = encode(row);
            slots_[position(key)] = key;
        }
    }

    bool contains(const Triple& row) const {
        const auto key = encode(row);
        return slots_[position(key)] == key;
    }

private:
    static std::uint64_t encode(const Triple& row) {
        std::uint64_t key = 0;
        for (const int literal : row) {
            key = (key << 19) | (static_cast<unsigned>(std::abs(literal)) * 2 + unsigned(literal < 0));
        }
        return key;
    }

    std::size_t position(std::uint64_t key) const {
        auto hash = (key ^ (key >> 29)) * 0x9e3779b97f4a7c15ULL;
        auto i = static_cast<std::size_t>(hash ^ (hash >> 32)) & mask_;
        while (slots_[i] && slots_[i] != key) i = (i + 1) & mask_;
        return i;
    }

    std::vector<std::uint64_t> slots_;
    std::size_t mask_;
};

Definition parity_definition(const parity::Equation& row, int output) {
    std::array<int, 3> pins{};
    std::ranges::copy_if(row.vars, pins.begin(), [output](int var) { return var != output; });
    return {row.rhs ? -output : output, pins[0], pins[1], pins[2], Op::parity};
}

void orient_parities(const std::vector<parity::Equation>& rows, std::vector<Definition>& drivers, bool ascending,
                     RecoveryStats& stats) {
    if (ascending) {
        for (const auto& row : rows) {
            const int out = row.vars.back();
            if (drivers[out].out) {
                ++stats.driver_conflicts;
            } else {
                drivers[out] = parity_definition(row, out);
            }
        }
        return;
    }
    // A variable with no outstanding consumer can be removed from the end of the DAG.
    // A parity relation with just one remaining occurrence of such a variable can drive it.
    struct Use {
        std::size_t directed = 0;
        std::size_t parity = 0;
        std::vector<std::size_t> rows;
    };
    std::vector<Use> uses(drivers.size());
    for (const auto& def : drivers) {
        for (const int pin : def.pins()) {
            if (pin) ++uses[std::abs(pin)].directed;
        }
    }
    for (std::size_t i = 0; i < rows.size(); ++i) {
        for (const int var : rows[i].vars) {
            uses[var].rows.push_back(i);
            ++uses[var].parity;
        }
    }
    std::vector<unsigned char> removed(drivers.size()), consumed(rows.size());
    std::vector<int> pending;
    const auto enqueue = [&](int var) {
        const auto& use = uses[var];
        if (!removed[var] && !use.directed && use.parity == (drivers[var].out ? 0U : 1U)) {
            removed[var] = 1;
            pending.push_back(var);
        }
    };
    for (std::size_t var = 1; var < uses.size(); ++var) enqueue(static_cast<int>(var));
    for (std::size_t i = 0; i < pending.size(); ++i) {
        const int var = pending[i];
        if (drivers[var].out) {
            for (const int pin : drivers[var].pins()) {
                if (!pin) continue;
                --uses[std::abs(pin)].directed;
                enqueue(std::abs(pin));
            }
        } else if (uses[var].parity) {
            const auto& candidates = uses[var].rows;
            const auto id = *std::ranges::find_if(candidates, [&](std::size_t row) { return !consumed[row]; });
            consumed[id] = 1;
            drivers[var] = parity_definition(rows[id], var);
            for (const int pin : rows[id].vars) {
                --uses[pin].parity;
                enqueue(pin);
            }
        }
    }
    stats.driver_conflicts += std::ranges::count(consumed, 0);
}

template<typename Record, typename Contains>
void count_coverage(const Cnf& formula, const std::vector<Definition>& drivers, RecoveryStats& stats,
                    Record record, Contains contains) {
    const auto add = [&](std::initializer_list<int> literals) {
        unsigned mask;
        const auto key = clause_pattern(literals, mask);
        record(key, mask);
    };
    for (const auto& [out, a, b, c, op, majority] : drivers) {
        if (!out) continue;
        ++stats.gates;
        if (majority) {
            add({-out, a, b}); add({-out, a, c}); add({-out, b, c});
            add({out, -a, -b}); add({out, -a, -c}); add({out, -b, -c});
        } else if (op == Op::parity) {
            ++stats.xor_gates;
            for (unsigned mask = 1; mask < (c ? 16U : 8U); ++mask) {
                if (!(std::popcount(mask) & 1)) continue;
                const auto sign = [&](int literal, unsigned bit) { return mask & bit ? -literal : literal; };
                if (c) add({sign(out, 1), sign(a, 2), sign(b, 4), sign(c, 8)});
                else add({sign(out, 1), sign(a, 2), sign(b, 4)});
            }
        } else if (op == Op::select) {
            ++stats.mux_gates;
            add({-a, -b, out}); add({-a, b, -out});
            add({a, -c, out}); add({a, c, -out});
        } else {
            add({-out, a}); add({-out, b}); add({out, -a, -b});
        }
    }
    clauses(formula, [&](std::span<const int> row) {
        ++stats.total;
        if (row.size() == 1) {
            ++stats.covered;
        } else if (row.size() >= 2 && row.size() <= 4) {
            unsigned mask;
            const auto key = clause_pattern(row, mask);
            stats.covered += key[0] && contains(key, mask);
        }
    });
}

void large_cover(const Cnf& formula, const std::vector<Definition>& drivers, RecoveryStats& stats,
                 SharedSupports* shared = nullptr) {
    if (shared) {
        count_coverage(formula, drivers, stats,
                       [&](const Quad& key, unsigned mask) { if (key[0]) shared->cover(key, mask); },
                       [&](const Quad& key, unsigned mask) { return shared->covered(key, mask); });
        return;
    }
    ClauseIndex cover;
    cover.reserve(drivers.size() * 3);
    count_coverage(formula, drivers, stats,
                   [&](const Quad& key, unsigned mask) { if (key[0]) cover[key] |= std::uint16_t{1} << mask; },
                   [&](const Quad& key, unsigned mask) {
                       const auto found = cover.find(key);
                       return found != cover.end() && (found->second & (1U << mask));
                   });
}

RecoveryAudit audit_definitions(const Cnf& formula, const std::vector<Definition>& drivers) {
    SharedSupports index(formula);
    RecoveryAudit audit;
    RecoveryStats core;
    count_coverage(formula, drivers, core, [&](const Quad& key, unsigned mask) {
        ++audit.defining_clauses;
        audit.missing_definitions += !key[0] || !index.cover(key, mask);
    }, [&](const Quad& key, unsigned mask) { return index.covered(key, mask); });

    ClauseIndex consensus;
    for (const auto& [out, a, b, c, op, majority] : drivers) {
        if (!out || op != Op::select || majority) continue;
        for (const auto row : {Triple{-b, -c, out}, Triple{b, c, -out}}) {
            unsigned mask;
            const auto key = clause_pattern(row, mask);
            if (key[0]) consensus[key] |= std::uint16_t{1} << mask;
        }
    }
    clauses(formula, [&](std::span<const int> row) {
        if (row.size() == 1) return;
        if (row.size() >= 2 && row.size() <= 4) {
            unsigned mask;
            const auto key = clause_pattern(row, mask);
            if (key[0] && index.covered(key, mask)) return;
            if (const auto it = consensus.find(key); key[0] && it != consensus.end() && (it->second & (1U << mask))) {
                ++audit.mux_consensus;
                return;
            }
        }
        ++audit.remaining_by_width[std::min<std::size_t>(5, row.size())];
    });
    return audit;
}

struct RecoveredDefinitionSet {
    std::vector<Definition> drivers;
    std::vector<int> units;
    std::vector<Definition> alternatives;
};

std::optional<RecoveredDefinitionSet> recover_definitions(const Cnf& formula, RecoveryStats& stats,
                                                          RecoveryIndex mode = RecoveryIndex::separate) {
    if (formula.variables > 150'000 || formula.literals.size() > 4'000'000) return std::nullopt;
    const bool compact = mode == RecoveryIndex::compact || mode == RecoveryIndex::compact_support;
    stats.phases.shared_index = mode == RecoveryIndex::shared || mode == RecoveryIndex::keyed_shared || compact;
    stats.phases.keyed_sort = mode == RecoveryIndex::keyed || mode == RecoveryIndex::keyed_shared || compact;
    using Clock = std::chrono::steady_clock;
    auto stamp = Clock::now();
    const auto mark = [&](std::size_t& phase) {
        const auto now = Clock::now();
        phase = std::chrono::duration_cast<std::chrono::microseconds>(now - stamp).count();
        stamp = now;
    };
    Encoding encoding;
    collect(formula, encoding, true);
    mark(stats.phases.collect_us);
    if (encoding.units.empty() || encoding.triples.empty()) return std::nullopt;
    auto rows = encoding.triples;
    for (auto& row : rows) std::ranges::sort(row);
    if (stats.phases.keyed_sort) {
        struct KeyedTriple {
            Triple key, original;
        };
        std::vector<KeyedTriple> keyed;
        keyed.reserve(rows.size());
        for (std::size_t i = 0; i < rows.size(); ++i) keyed.push_back({rows[i], encoding.triples[i]});
        std::ranges::sort(keyed, {}, &KeyedTriple::key);
        for (std::size_t i = 0; i < rows.size(); ++i) {
            rows[i] = keyed[i].key;
            encoding.triples[i] = keyed[i].original;
        }
    } else {
        std::ranges::sort(rows);
        std::ranges::sort(encoding.triples, {}, [](Triple row) {
            std::ranges::sort(row);
            return row;
        });
    }
    mark(stats.phases.index_us);
    std::vector<Definition> drivers(formula.variables + 1);
    orient(encoding, drivers, true);
    const auto definitions = std::ranges::count_if(drivers, [](const Definition& def) { return def.out; });
    const auto ascending_defs = std::ranges::count_if(drivers, [](const Definition& def) {
        return std::abs(def.out) > std::max(std::abs(def.left), std::abs(def.right));
    });
    const bool ascending = definitions >= 4 && ascending_defs * 20 >= definitions * 19;
    if (ascending && definitions != ascending_defs) {
        std::ranges::fill(drivers, Definition{});
        encoding = {};
        collect(formula, encoding, true);
        orient(encoding, drivers, true, true);
    }
    mark(stats.phases.and_orientation_us);
    std::vector<Definition> alternatives;
    if (compact) {
        const auto last = std::ranges::unique(rows).begin();
        rows.erase(last, rows.end());
        const CompactTriples index(rows);
        mark(stats.phases.triple_index_us);
        MajorityPairs pairs(drivers.size());
        MuxHalves halves;
        for (const auto& row : rows) {
            find_majority_pairs(index, row, drivers, ascending, pairs);
            find_mux_halves(index, row, halves);
        }
        mark(stats.phases.combined_recognition_us);
        orient_majorities(pairs, drivers, stats, ascending ? nullptr : &alternatives);
        mark(stats.phases.majority_us);
        DriverScan scan(drivers, ascending, true);
        orient_mux_halves(halves, scan, ascending);
        mark(stats.phases.mux_us);
    } else {
        std::optional<TripleIndex> index;
        // Keep the MUX index's iteration order because it caps the branches considered.
        if (stats.phases.shared_index) index.emplace(index_triples(rows));
        if (index) majority_definitions(*index, drivers, ascending, stats);
        else majority_definitions(index_triples(rows, true), drivers, ascending, stats);
        mark(stats.phases.majority_us);
        DriverScan scan(drivers, ascending, true);
        if (index) mux_definitions(*index, scan, ascending);
        else mux_definitions(index_triples(rows), scan, ascending);
        mark(stats.phases.mux_us);
    }
    std::optional<SharedSupports> supports;
    if (mode == RecoveryIndex::compact_support) supports.emplace(formula);
    auto* shared = supports ? &*supports : nullptr;
    const auto equations = packed_equations(formula, shared);
    mark(stats.phases.parity_index_us);
    orient_parities(equations, drivers, ascending, stats);
    mark(stats.phases.parity_orientation_us);
    std::ranges::sort(encoding.units);
    large_cover(formula, drivers, stats, shared);
    mark(stats.phases.cover_us);
    return RecoveredDefinitionSet{std::move(drivers), std::move(encoding.units), std::move(alternatives)};
}

std::optional<Recovered> resolve_majority_cycle(const Cnf& formula, const RecoveredDefinitionSet& definitions,
                                                RecoveryStats& stats, PackedFusion fusion) {
    constexpr std::size_t max_alternatives = 4;
    if (definitions.alternatives.empty() || definitions.alternatives.size() > max_alternatives ||
        stats.driver_conflicts != 1 || stats.total - stats.covered > 4) {
        return std::nullopt;
    }
    const auto references = [](const Definition& def, int var) {
        return std::ranges::any_of(def.pins(), [&](int pin) { return std::abs(pin) == var; });
    };
    const auto& drivers = definitions.drivers;
    for (const auto& choice : definitions.alternatives) {
        const auto pins = choice.pins();
        for (std::size_t i = 0; i < pins.size(); ++i) {
            const auto a = std::abs(pins[i]), b = std::abs(pins[(i + 1) % pins.size()]);
            if (!drivers[a].majority || !drivers[b].majority ||
                !references(drivers[a], b) || !references(drivers[b], a) ||
                !references(drivers[a], choice.out) || !references(drivers[b], choice.out)) {
                continue;
            }
            if (stats.phases.orientation_attempts == max_alternatives) return std::nullopt;
            ++stats.phases.orientation_attempts;
            auto trial = drivers;
            trial[choice.out] = choice;
            trial[a] = {};
            trial[b] = {};
            auto net = order(trial, definitions.units, fusion);
            if (!net) continue;
            RecoveryStats cover;
            const auto checking = std::chrono::steady_clock::now();
            large_cover(formula, trial, cover);
            stats.phases.cover_us += std::chrono::duration_cast<std::chrono::microseconds>(
                std::chrono::steady_clock::now() - checking).count();
            if (cover.covered != cover.total) continue;
            stats.gates = cover.gates;
            stats.covered = cover.covered;
            stats.xor_gates = cover.xor_gates;
            stats.mux_gates = cover.mux_gates;
            --stats.majority_gates;
            stats.phases.orientation_resolved = true;
            return net;
        }
    }
    return std::nullopt;
}

std::optional<std::vector<int>> recover_large(const Cnf& formula, RecoveryStats& stats, bool adaptive_budget,
                                              const PackedPolicy& policy, RecoveryIndex index) {
    const auto start = std::chrono::steady_clock::now();
    const auto definitions = recover_definitions(formula, stats, index);
    if (!definitions) return std::nullopt;
    const auto ordering = std::chrono::steady_clock::now();
    auto net = order(definitions->drivers, definitions->units, policy.fusion);
    const auto cover_us = stats.phases.cover_us;
    if (!net) net = resolve_majority_cycle(formula, *definitions, stats, policy.fusion);
    stats.phases.order_us = std::chrono::duration_cast<std::chrono::microseconds>(
        std::chrono::steady_clock::now() - ordering).count() - (stats.phases.cover_us - cover_us);
    stats.setup_us = std::chrono::duration_cast<std::chrono::microseconds>(
        std::chrono::steady_clock::now() - start).count();
    if (!net) return std::nullopt;
    if (policy.audit_recovered_clauses && !stats.phases.orientation_resolved) {
        stats.audit = audit_definitions(formula, definitions->drivers);
    }
    stats.inputs = net->graph.inputs;
    if ((policy.interval && stats.covered != stats.total) ||
        (adaptive_budget && stats.covered * 20 < stats.total * 19)) {
        stats.packed.stop = "coverage";
        return std::nullopt;
    }
    std::vector<int> fixed_inputs;
    if (policy.pin_recovered_inputs) {
        int previous = 0;
        for (const int unit : definitions->units) {
            if (unit == previous) continue;
            previous = unit;
            const auto pin = net->variables[std::abs(unit)] ^ (unit < 0);
            const auto input = static_cast<int>(pin / 2);
            if (input && static_cast<std::size_t>(input) <= net->graph.inputs) {
                fixed_inputs.push_back((pin & 1) ? -input : input);
                if (policy.interval) stats.interval_fixed_literals.push_back(unit);
            }
        }
    }
    const auto begin = std::chrono::steady_clock::now();
    const auto kernel = policy.recovery_kernel.value_or(adaptive_budget ? PackedKernel::adaptive : PackedKernel::avx2);
    const auto witness = packed_witness(net->graph, fixed_inputs, stats.packed,
                                        adaptive_budget ? PackedLimit::adaptive : PackedLimit::timed,
                                        kernel, policy, net->ternary);
    stats.packed_seconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - begin).count();
    stats.batches = stats.packed.batches;
    for (const auto index : stats.packed.counter_inputs) stats.counter_variables.push_back(net->inputs[index]);
    auto model = witness ? lift(formula, *net, *witness, &stats.phases) : std::nullopt;
    stats.model_rejected = witness && !model;
    return model;
}

struct UnitConflict {
    int literal;
    std::size_t first, second;
};

std::optional<UnitConflict> complementary_units(const Cnf& input, std::span<const int> aliases) {
    std::vector<std::size_t> units(2 * aliases.size());
    std::optional<UnitConflict> contradiction;
    std::size_t index = 0;
    clauses(input, [&](std::span<const int> row) {
        ++index;
        if (contradiction || row.empty() || row.size() > 2) {
            return;
        }
        const int lit = representative(aliases, row.front());
        if (row.size() == 2 && representative(aliases, row.back()) != lit) {
            return;
        }
        const auto slot = 2 * std::abs(lit) + (lit < 0);
        if (units[slot ^ 1]) {
            contradiction = {lit, units[slot ^ 1], index};
        }
        units[slot] = index;
    });
    return contradiction;
}

void rewrite_shared(const Cnf& input, SharedCnf& result, bool proof) {
    std::unordered_set<Triple, TripleHash> seen;
    std::string deletions;
    std::vector<int> row;
    clauses(input, [&](std::span<const int> original) {
        ++result.original_clauses;
        row.clear();
        bool changed = false;
        for (const int lit : original) {
            const int alias = representative(result.aliases, lit);
            changed |= alias != lit;
            row.push_back(alias);
        }
        if (changed) {
            if (proof) {
                proof_step(deletions, original, true);
            }
            std::ranges::sort(row, {}, [](int lit) { return 2 * std::abs(lit) + (lit < 0); });
            row.erase(std::unique(row.begin(), row.end()), row.end());
            if (std::ranges::adjacent_find(row, [](int a, int b) { return a == -b; }) != row.end()) {
                return;
            }
            if (row.size() <= 3) {
                Triple short_row{};
                std::ranges::copy(row, short_row.begin());
                if (!seen.insert(short_row).second) {
                    return;
                }
            }
            if (proof) {
                proof_step(result.proof_prefix, row);
            }
        }
        ++result.loaded_clauses;
        result.formula.literals.insert(result.formula.literals.end(), row.begin(), row.end());
        result.formula.literals.push_back(0);
    });
    result.proof_prefix += deletions;
    if (proof) {
        for (int var = 1; var <= input.variables; ++var) {
            if (result.aliases[var] != var) {
                equivalence(result.proof_prefix, var, result.aliases[var], true);
            }
        }
    }
}
}  // namespace

std::optional<std::vector<int>> affine_witness(const Cnf& formula, std::span<const int> assumptions,
                                               parity::AffineMode mode, AffineSearchStats& stats) {
    using Clock = std::chrono::steady_clock;
    using Stop = AffineSearchStop;
    const auto micros = [](auto duration) { return std::chrono::duration_cast<std::chrono::microseconds>(duration).count(); };
    const auto skip = [&](Stop stop) { stats.stop = stop; return std::nullopt; };
    constexpr std::size_t max_terms = 4096;
    if (formula.variables > 128 || formula.xors.empty() || formula.literals.empty() || assumptions.size() > 128 ||
        formula.literals.size() > max_terms || formula.xors.size() > max_terms) return skip(Stop::outside_scope);
    std::size_t terms = formula.literals.size();
    for (const auto& row : formula.xors) terms += row.size();
    if (terms > max_terms) return skip(Stop::outside_scope);

    const auto start = Clock::now();
    const auto native = parity::native_equations(formula);
    auto rows = native;
    bool mixed = false;
    clauses(formula, [&](auto clause) {
        if (clause.size() == 1) rows.push_back(parity::normalize(clause));
        else mixed = true;
    });
    if (!mixed) return skip(Stop::outside_scope);
    for (const int lit : assumptions) rows.push_back(parity::normalize(std::span(&lit, 1)));
    parity::Stats work;
    const auto affine = parity::affine_decide(formula.variables, rows, mode, work, false, true);
    const auto parameterized = Clock::now();
    stats.parameterize_us = micros(parameterized - start);
    if (affine.status == 20) return skip(Stop::inconsistent);
    if (affine.status != 10) return skip(Stop::inconclusive);
    stats.rank = work.affine_rank;
    if (!stats.rank) return skip(Stop::no_rank);
    stats.coordinates = formula.variables - stats.rank;
    if (stats.coordinates > 12) return skip(Stop::coordinate_limit);
    stats.domain = std::size_t{1} << stats.coordinates;
    if (stats.domain * (1 + stats.coordinates + work.affine_terms + formula.literals.size()) > 4'000'000) {
        return skip(Stop::work_limit);
    }

    Recovered net{Graph(stats.coordinates), std::vector<Signal>(formula.variables + 1), {}, {}};
    Signal next_input = 2;
    for (int variable = 1; variable <= formula.variables; ++variable) {
        const auto& pivot = affine.pivots[variable];
        if (pivot.vars.empty()) {
            net.variables[variable] = next_input;
            next_input += 2;
            continue;
        }
        Signal value = 0;
        for (const int pin : std::span(pivot.vars).first(pivot.vars.size() - 1)) {
            value = value ? net.graph.add(Op::parity, value, net.variables[pin]) : net.variables[pin];
        }
        net.variables[variable] = value ^ pivot.rhs;
    }
    Signal output = 1;
    clauses(formula, [&](auto clause) {
        Signal all_false = 1;
        for (const int lit : clause) {
            const Signal false_signal = net.variables[std::abs(lit)] ^ (lit > 0);
            all_false = all_false == 1 ? false_signal : net.graph.add(Op::conjunction, all_false, false_signal);
        }
        output = output == 1 ? all_false ^ 1 : net.graph.add(Op::conjunction, output, all_false ^ 1);
    });
    net.graph.outputs.push_back(output);
    const auto rebuilt = Clock::now();
    stats.nodes = net.graph.nodes.size();
    stats.rebuild_us = micros(rebuilt - parameterized);
    PackedStats search;
    const auto inputs = packed_witness(net.graph, {}, search, PackedLimit::larger, PackedKernel::wide);
    const auto searched = Clock::now();
    stats.enumerate_us = micros(searched - rebuilt);
    stats.assignments = search.assignments;
    if (!inputs) return skip(Stop::exhausted);
    auto model = lift(formula, net, *inputs);
    if (!model || !std::ranges::all_of(rows, [&](const auto& row) {
            bool value = false;
            for (const int pin : row.vars) value ^= (*model)[pin - 1] > 0;
            return value == row.rhs;
        })) {
        throw std::logic_error("affine projection witness violates the original query");
    }
    stats.reconstruct_us = micros(Clock::now() - searched);
    stats.stop = Stop::hit;
    return model;
}

std::optional<std::vector<int>> recover_witness(const Cnf& formula, Recovery mode, RecoveryStats& stats,
                                                std::vector<int>* phases, bool choose_cubes, bool adaptive_budget,
                                                const PackedPolicy& policy, RecoveryIndex index) {
    if (mode == Recovery::large) return recover_large(formula, stats, adaptive_budget, policy, index);
    if (mode >= Recovery::xor_gates) {
        return recover_mixed(formula, mode, stats, phases, choose_cubes);
    }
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
    if (!model && choose_cubes) choose_input_cubes(*net, stats);
    return model ? lift(formula, *net, *model) : std::nullopt;
}

bool refute_cnf_miter(const Cnf& formula, const char* proof, std::string_view digest, std::ostream& diagnostics) {
    if (!formula.xors.empty() || formula.variables < 24 || formula.variables > 4096 ||
        formula.literals.size() > 100'000) return false;
    const auto begin = std::chrono::steady_clock::now();
    RecoveryStats stats;
    const auto recovered = recover_definitions(formula, stats);
    if (!recovered || recovered->units.size() != 1) return false;
    const auto& drivers = recovered->drivers;
    const auto ordering = ordered_variables(drivers);
    if (ordering.size() + 1 != drivers.size()) return false;
    const auto input_count = std::ranges::count_if(ordering, [&](int var) { return !drivers[var].out; });
    if (input_count < 4 || input_count > 32 || input_count % 2) return false;

    const auto signal = [](int lit) { return static_cast<Signal>(2 * std::abs(lit) + (lit < 0)); };
    const int root = recovered->units.front();
    std::vector<int> pending{root};
    std::array<std::vector<int>, 2> words;
    while (!pending.empty() && words[0].size() <= 32 && pending.size() <= 32) {
        const int lit = pending.back();
        pending.pop_back();
        const auto& def = drivers[std::abs(lit)];
        if (def.op == Op::conjunction && def.out == -lit) {
            pending.push_back(-def.right);
            pending.push_back(-def.left);
        } else if (def.op == Op::parity && !def.third) {
            words[0].push_back(def.left);
            words[1].push_back(def.right * (def.out == lit ? 1 : -1));
        } else {
            return false;
        }
    }
    if (!pending.empty() || words[0].empty() || words[0].size() > static_cast<std::size_t>(input_count)) return false;

    // The matched half/full adders implement the same local weighted identity as the AIG proof.
    const auto support = [](const Definition& def) {
        auto pins = def.pins();
        for (auto& pin : pins) pin = std::abs(pin);
        std::ranges::sort(pins);
        return pins;
    };
    std::map<Triple, std::vector<const Definition*>> sums;
    std::vector<CarryStep> candidates;
    for (const auto& def : drivers) {
        if (def.op == Op::parity) {
            sums[support(def)].push_back(&def);
            // At the most significant retained bit a carry leaves the modulus.
            candidates.push_back({{signal(def.left), signal(def.right), signal(def.third)}, signal(def.out), 0});
        }
    }
    for (const auto& def : drivers) {
        if (!def.out || (def.op != Op::conjunction && !def.majority)) continue;
        const auto found = sums.find(support(def));
        if (found == sums.end()) continue;
        for (const auto* sum : found->second) {
            const bool flip = (sum->left < 0) ^ (sum->right < 0) ^ (sum->third < 0) ^
                              (def.left < 0) ^ (def.right < 0) ^ (def.third < 0);
            candidates.push_back({{signal(def.left), signal(def.right), signal(def.third)},
                                  signal(sum->out) ^ flip, signal(def.out)});
        }
    }
    std::vector<std::size_t> rank(drivers.size());
    for (std::size_t i = 0; i < ordering.size(); ++i) rank[ordering[i]] = i;
    std::ranges::stable_sort(candidates, std::greater{}, [&](const CarryStep& step) {
        return step.carry ? std::min(rank[step.sum / 2], rank[step.carry / 2]) : rank[step.sum / 2];
    });
    const auto mask = (std::uint64_t{1} << words[0].size()) - 1;
    std::array<std::vector<CarryStep>, 2> used;
    std::array<std::vector<std::uint64_t>, 2> residual;
    for (unsigned lane = 0; lane < 2; ++lane) {
        auto& weights = residual[lane];
        weights.resize(2 * drivers.size());
        for (std::size_t bit = 0; bit < words[lane].size(); ++bit) weights[signal(words[lane][bit])] += std::uint64_t{1} << bit;
        used[lane] = reduce_weighted(candidates, weights, mask);
        for (std::size_t var = 1; var < drivers.size(); ++var) {
            const auto complement = weights[2 * var + 1];
            weights[1] = (weights[1] + complement) & mask;
            weights[2 * var] = (weights[2 * var] - complement) & mask;
            weights[2 * var + 1] = 0;
        }
        weights[0] = 0;  // The absent input of a half adder is false.
    }
    const bool proved = residual[0] == residual[1] && !used[0].empty() && !used[1].empty();
    const double setup = std::chrono::duration<double>(std::chrono::steady_clock::now() - begin).count();
    diagnostics << "c cnf_miter_stats inputs=" << input_count << " output_bits=" << words[0].size()
                << " left_steps=" << used[0].size() << " right_steps=" << used[1].size()
                << " setup_seconds=" << setup << " proved=" << proved << '\n';
    if (!proved) return false;
    if (proof) {
        std::ofstream out;
        out.exceptions(std::ios::badbit | std::ios::failbit);
        out.open(proof, std::ios::binary);
        out << "hybrid-arith-cnf 1 " << digest << '\n';
        out << root << ' ' << stats.gates << '\n';
        for (const auto& def : drivers) {
            if (!def.out) continue;
            const auto type = def.majority ? "maj" : def.op == Op::parity ? "xor" :
                              def.op == Op::select ? "mux" : "and";
            out << type << ' ' << def.out << ' ' << def.left << ' ' << def.right << ' ' << def.third << '\n';
        }
        for (unsigned lane = 0; lane < 2; ++lane) {
            out << words[lane].size();
            for (const int lit : words[lane]) out << ' ' << lit;
            out << '\n' << used[lane].size() << '\n';
            for (const auto& step : used[lane]) {
                for (const auto pin : step.inputs) out << pin << ' ';
                out << step.sum << ' ' << step.carry << '\n';
            }
        }
        out.close();
    }
    return true;
}

std::optional<SharedCnf> share_gates(const Cnf& formula, bool proof, bool compact, std::string_view digest) {
    if (formula.variables > 65'536 || formula.literals.size() > 1'200'000) {
        return std::nullopt;
    }
    Encoding encoding;
    if (!collect(formula, encoding, true)) {
        return std::nullopt;
    }
    std::vector<Definition> drivers(static_cast<std::size_t>(formula.variables) + 1);
    orient(encoding, drivers, true);
    SharedCnf result;
    result.formula.variables = formula.variables;
    result.aliases.resize(drivers.size());
    std::iota(result.aliases.begin(), result.aliases.end(), 0);
    std::unordered_map<std::uint64_t, int> representatives;
    std::vector<std::array<int, 6>> substitutions;
    for (const int var : ordered_variables(drivers)) {
        const auto& def = drivers[var];
        if (def.out) {
            const int a = representative(result.aliases, def.left), b = representative(result.aliases, def.right);
            const auto [entry, inserted] = representatives.emplace(key(a, b), def.out);
            if (!inserted) {
                result.aliases[var] = def.out > 0 ? entry->second : -entry->second;
                ++result.merged;
                if (proof && compact) {
                    const auto& other = drivers[std::abs(entry->second)];
                    substitutions.push_back({def.out, def.left, def.right, other.out, other.left, other.right});
                } else if (proof) {
                    equivalence(result.proof_prefix, var, result.aliases[var]);
                }
            }
        }
    }
    if (!result.merged) {
        return std::nullopt;
    }
    if (const auto conflict = complementary_units(formula, result.aliases)) {
        result.original_clauses = std::ranges::count(formula.literals, 0);
        if (compact) {
            result.closed = true;
            if (proof) {
                std::ostringstream out;
                out << "hybrid-share 1 " << digest << '\n'
                    << substitutions.size() << ' ' << conflict->first << ' ' << conflict->second << '\n';
                for (const auto& step : substitutions) {
                    for (std::size_t i = 0; i < step.size(); ++i) {
                        out << step[i] << (i + 1 == step.size() ? '\n' : ' ');
                    }
                }
                result.proof_prefix = std::move(out).str();
            }
            return result;
        }
        if (proof) {
            const std::array first{conflict->literal}, second{-conflict->literal};
            proof_step(result.proof_prefix, first);
            proof_step(result.proof_prefix, second);
            proof_step(result.proof_prefix, {});
        }
        result.formula.literals.push_back(0);
        result.loaded_clauses = 1;
    } else {
        if (compact) {
            const auto gates = std::ranges::count_if(drivers, [](const Definition& def) { return def.out; });
            if (2 * result.merged < static_cast<std::size_t>(gates)) {
                return std::nullopt;
            }
            for (const auto& item : substitutions) {
                equivalence(result.proof_prefix, item[0], item[3]);
            }
        }
        rewrite_shared(formula, result, proof);
    }
    return result;
}

void lift_shared_model(const Cnf& original, const SharedCnf& shared, std::vector<int>& model) {
    for (int var = 1; var <= original.variables; ++var) {
        const int literal = shared.aliases[var];
        model[var - 1] = model[std::abs(literal) - 1] == literal ? var : -var;
    }
    if (!satisfies_cnf(original, model)) {
        throw std::logic_error("shared gate model fails a clause of the original CNF");
    }
}
}  // namespace circuit
