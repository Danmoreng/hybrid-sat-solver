#include "circuit/recover.hpp"
#include "drat.hpp"

#include <algorithm>
#include <cstdlib>
#include <numeric>
#include <sstream>
#include <stdexcept>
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

struct Definition { int out = 0, left = 0, right = 0; };

// For o = (a AND b) the three clauses are (o,-a,-b), (-o,a), (-o,b).
// Only commit forced orientations. Ambiguous or incomplete covers go to CDCL.
bool orient(Encoding& encoding, std::vector<Definition>& drivers, bool partial = false) {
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
    return partial || pending.empty();
}

struct Recovered {
    Graph graph;
    std::vector<Signal> variables;  // signal giving each original variable's positive value
};

std::vector<int> ordered_variables(const std::vector<Definition>& drivers) {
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
    for (std::size_t i = 0; i < ready.size(); ++i) {
        const int var = ready[i];
        for (const int next : uses[var]) {
            if (!--waiting[next]) ready.push_back(next);
        }
    }
    return ready;
}

std::optional<Recovered> order(const std::vector<Definition>& drivers, const std::vector<int>& units) {
    const auto ready = ordered_variables(drivers);
    if (ready.size() + 1 != drivers.size()) return std::nullopt;
    const auto first_gate = std::ranges::find_if(ready, [&](int var) { return drivers[var].out; });
    Recovered net{Graph(static_cast<std::size_t>(first_gate - ready.begin())),
                  std::vector<Signal>(drivers.size())};
    const auto signal = [&](int lit) { return net.variables[std::abs(lit)] ^ (lit < 0); };
    for (std::size_t i = 0; i < ready.size(); ++i) {
        const int var = ready[i];
        const auto& def = drivers[var];
        net.variables[var] = def.out
            ? net.graph.add(Op::conjunction, signal(def.left), signal(def.right)) ^ (def.out < 0)
            : static_cast<Signal>(2 * (i + 1));
    }
    auto root = signal(units.front());
    for (std::size_t i = 1; i < units.size(); ++i)
        root = net.graph.add(Op::conjunction, root, signal(units[i]));
    net.graph.outputs.push_back(root);
    return net;
}

bool satisfies(const Cnf& formula, std::span<const int> model) {
    bool satisfied = false;
    for (const int literal : formula.literals) {
        if (literal) {
            satisfied |= model[std::abs(literal) - 1] == literal;
        } else {
            if (!satisfied) return false;
            satisfied = false;
        }
    }
    return true;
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
    return satisfies(formula, model) ? std::optional(std::move(model)) : std::nullopt;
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
    if (!satisfies(original, model)) {
        throw std::logic_error("shared gate model fails a clause of the original CNF");
    }
}
}  // namespace circuit
