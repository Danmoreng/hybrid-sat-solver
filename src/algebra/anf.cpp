#include "algebra/anf.hpp"

#include <algorithm>
#include <charconv>
#include <cctype>
#include <cstdlib>
#include <limits>
#include <iterator>
#include <map>
#include <set>
#include <stdexcept>
#include <string>

namespace anf {

bool TermOrder::operator()(const Monomial& a, const Monomial& b) const {
    if (a.size() != b.size()) {
        return a.size() > b.size();
    }
    return a < b;
}

Polynomial canonical(Polynomial terms) {
    for (auto& term : terms) {
        std::ranges::sort(term);
        const auto duplicates = std::ranges::unique(term);
        term.erase(duplicates.begin(), duplicates.end());
    }
    std::ranges::sort(terms, TermOrder{});
    Polynomial result;
    for (auto& term : terms) {
        if (!result.empty() && result.back() == term) {
            result.pop_back();
        } else {
            result.push_back(std::move(term));
        }
    }
    return result;
}

Polynomial add(const Polynomial& a, const Polynomial& b) {
    Polynomial result;
    std::ranges::set_symmetric_difference(a, b, std::back_inserter(result), TermOrder{});
    return result;
}

Polynomial multiply(const Polynomial& a, const Polynomial& b) {
    Polynomial result;
    for (const auto& left : a) {
        for (const auto& right : b) {
            Monomial product;
            std::ranges::set_union(left, right, std::back_inserter(product));
            result.push_back(std::move(product));
        }
    }
    return canonical(std::move(result));
}

Polynomial substitute(const Polynomial& polynomial, Variable var, const Polynomial& replacement) {
    Polynomial expanded;
    for (auto term : polynomial) {
        const auto found = std::ranges::lower_bound(term, var);
        if (found == term.end() || *found != var) {
            expanded.push_back(std::move(term));
            continue;
        }
        term.erase(found);
        auto products = multiply(Polynomial{std::move(term)}, replacement);
        expanded.insert(expanded.end(), std::make_move_iterator(products.begin()),
                        std::make_move_iterator(products.end()));
    }
    return canonical(std::move(expanded));
}

namespace {
Variable parse_var(std::string_view field) {
    if (!field.starts_with('x')) {
        throw std::runtime_error("expected an ANF variable of the form xN or x(N)");
    }
    field.remove_prefix(1);
    if (field.starts_with('(') && field.ends_with(')')) {
        field.remove_prefix(1);
        field.remove_suffix(1);
    }
    Variable index;
    const auto [end, ec] = std::from_chars(field.data(), field.data() + field.size(), index);
    if (ec != std::errc{} || end != field.data() + field.size() ||
        index >= std::numeric_limits<int>::max() - 1) {
        throw std::runtime_error("invalid zero-based ANF variable");
    }
    return index + 1;
}

std::vector<std::string_view> split(std::string_view line, char separator) {
    std::vector<std::string_view> tokens;
    while (true) {
        const auto next = line.find(separator);
        tokens.push_back(line.substr(0, next));
        if (next == std::string_view::npos) {
            return tokens;
        }
        line.remove_prefix(next + 1);
    }
}

Polynomial signal(circuit::Signal lit) {
    if (lit < 2) {
        return lit ? Polynomial{{}} : Polynomial{};
    }
    if (lit & 1) {
        return {{lit / 2}, {}};
    }
    return {{lit / 2}};
}

circuit::Signal monomial_signal(circuit::Graph& graph, const Monomial& monomial) {
    if (monomial.empty()) {
        return 1;
    }
    circuit::Signal product = 2 * monomial.front();
    for (std::size_t i = 1; i < monomial.size(); ++i) {
        product = graph.add(circuit::Op::conjunction, product, 2 * monomial[i]);
    }
    return product;
}

circuit::Signal satisfied(circuit::Graph& graph, const Polynomial& equation,
                          std::map<Monomial, circuit::Signal>* products) {
    circuit::Signal sum = 0;
    for (const auto& term : equation) {
        circuit::Signal value;
        if (products && term.size() > 1) {
            auto [entry, fresh] = products->try_emplace(term, 0);
            if (fresh) {
                entry->second = monomial_signal(graph, term);
            }
            value = entry->second;
        } else {
            value = monomial_signal(graph, term);
        }
        if (sum < 2) {
            sum ^= value;
        } else if (value < 2) {
            sum ^= value;
        } else {
            sum = graph.add(circuit::Op::parity, sum, value);
        }
    }
    return sum ^ 1;
}

void enforce(circuit::Graph& graph, const Polynomial& equation,
             std::map<Monomial, circuit::Signal>* products = nullptr) {
    const auto next = satisfied(graph, equation, products);
    auto& constraint = graph.outputs.front();
    if (constraint == 0 || next == 1) {
        return;
    }
    if (next == 0 || constraint == 1) {
        constraint = next;
    } else {
        constraint = graph.add(circuit::Op::conjunction, constraint, next);
    }
}

struct Exhausted {};

class Reducer {
public:
    explicit Reducer(const Limits& limits)
        : limits_(limits), work_(limits.work), deadline_(std::chrono::steady_clock::now() + limits.time) {}

    Trace run(const System& system) {
        trace_.source_count = system.equations.size();
        try {
            std::vector<std::size_t> current;
            for (const auto& row : system.equations) {
                const auto id = insert(row, Rule::source);
                if (!row.empty()) {
                    current.push_back(id);
                    seen_facts_.insert(row);
                }
            }
            for (std::size_t pass = 0; pass < 3 && !current.empty(); ++pass) {
                ++trace_.passes;
                std::map<Monomial, std::size_t, TermOrder> pivot;
                for (auto id : current) {
                    while (!polynomial(id).empty()) {
                        const auto [where, fresh] = pivot.try_emplace(polynomial(id).front(), id);
                        if (fresh) {
                            break;
                        }
                        const auto other = where->second;
                        charge(polynomial(id).size() + polynomial(other).size());
                        id = insert(add(polynomial(id), polynomial(other)), Rule::add, id, other);
                    }
                }
                std::vector<std::pair<Variable, std::size_t>> replacements;
                current.clear();
                for (const auto& [lead, id] : pivot) {
                    current.push_back(id);
                    const auto& row = polynomial(id);
                    if (lead.empty()) {
                        learn(id);
                        return std::move(trace_);
                    }
                    if (lead.size() == 1) {
                        if (row.size() <= 5) {
                            if (trace_.rows[id].rule != Rule::source) {
                                learn(id);
                            }
                            replacements.emplace_back(lead.front(), id);
                        }
                    } else if (row.size() == 2 && row.back().empty()) {
                        for (const auto var : lead) {
                            const Polynomial unit{{var}, {}};
                            if (!seen_facts_.contains(unit)) {
                                const auto derived = insert(unit, Rule::product_unit, id, 0, var);
                                current.push_back(derived);
                                learn(derived);
                                replacements.emplace_back(var, derived);
                            }
                        }
                    }
                }
                bool progress = false;
                for (auto& id : current) {
                    for (const auto [var, relation] : replacements) {
                        if (id == relation || polynomial(id).empty() || polynomial(id).front().size() < 2) {
                            continue;
                        }
                        const auto& row = polynomial(id);
                        charge(row.size());
                        if (!std::ranges::any_of(row, [var](const auto& term) { return std::ranges::binary_search(term, var); })) {
                            continue;
                        }
                        const auto& equation = polynomial(relation);
                        Polynomial replacement;
                        for (const auto& term : equation) {
                            if (term != Monomial{var}) {
                                replacement.push_back(term);
                            }
                        }
                        charge(row.size() * std::max(std::size_t{1}, replacement.size()));
                        auto updated = substitute(row, var, replacement);
                        if (updated == row) {
                            continue;
                        }
                        id = insert(std::move(updated), Rule::substitute, id, relation, var);
                        ++trace_.substitutions;
                        progress = true;
                        if (!polynomial(id).empty() && polynomial(id).front().size() <= 1) {
                            learn(id);
                            if (polynomial(id).front().empty()) {
                                return std::move(trace_);
                            }
                        }
                    }
                }
                if (!progress) {
                    break;
                }
            }
        } catch (const Exhausted&) {
            trace_.exhausted = true;
        }
        return std::move(trace_);
    }

private:
    const Limits& limits_;
    std::size_t work_;
    std::chrono::steady_clock::time_point deadline_;
    Trace trace_;
    std::set<Polynomial> seen_facts_;

    void charge(std::size_t amount) {
        if (amount > work_ || std::chrono::steady_clock::now() >= deadline_) {
            throw Exhausted{};
        }
        work_ -= amount;
    }

    std::size_t insert(Polynomial row, Rule rule, std::size_t a = 0, std::size_t b = 0, Variable var = 0) {
        charge(row.size());
        if (trace_.rows.size() >= limits_.rows || row.size() > limits_.terms_per_row ||
            trace_.stored_terms + row.size() > limits_.terms ||
            (!row.empty() && row.front().size() > limits_.maximum_degree)) {
            throw Exhausted{};
        }
        const auto id = trace_.rows.size();
        trace_.stored_terms += row.size();
        trace_.rows.push_back({std::move(row), rule, a, b, var});
        return id;
    }

    const Polynomial& polynomial(std::size_t id) const {
        return trace_.rows[id].polynomial;
    }

    void learn(std::size_t id) {
        const auto& row = polynomial(id);
        if (row.size() == 1 && row.front().empty()) {
            trace_.facts.assign(1, id);
        } else if (row.size() <= 5 && trace_.facts.size() < 256 && seen_facts_.insert(row).second) {
            trace_.facts.push_back(id);
        }
    }
};
}  // namespace

System read(std::istream& in) {
    System system;
    std::string line;
    while (std::getline(in, line)) {
        const auto start = line.find_first_not_of(" \r\t\f\v");
        if (start == std::string::npos || line[start] == 'c') {
            continue;
        }
        std::erase_if(line, [](unsigned char byte) { return std::isspace(byte); });
        Polynomial terms;
        for (const auto raw : split(line, '+')) {
            Monomial term;
            bool zero = false;
            for (const auto factor : split(raw, '*')) {
                if (factor == "0") {
                    zero = true;
                } else if (factor != "1") {
                    const auto var = parse_var(factor);
                    system.variables = std::max(system.variables, std::size_t(var));
                    term.push_back(var);
                }
            }
            if (!zero) {
                terms.push_back(std::move(term));
            }
        }
        system.equations.push_back(canonical(std::move(terms)));
    }
    if (!in.eof()) {
        throw std::runtime_error("failed to read ANF stream");
    }
    return system;
}

void require_assumptions(System& original, std::span<const int> assumptions) {
    for (const auto lit : assumptions) {
        const auto variable = std::abs(std::int64_t(lit));
        if (!variable || std::size_t(variable) > original.variables) {
            throw std::runtime_error("assumption outside original ANF variables");
        }
        Polynomial equation{{static_cast<Variable>(variable)}};
        if (lit > 0) {
            equation.push_back({});
        }
        original.equations.push_back(std::move(equation));
    }
}

System from_circuit(const circuit::Graph& graph) {
    System system{graph.nodes.size() - 1, {}};
    for (std::size_t var = graph.inputs + 1; var < graph.nodes.size(); ++var) {
        const auto& gate = graph.nodes[var];
        const auto a = signal(gate.args[0]), b = signal(gate.args[1]);
        Polynomial operation;
        if (gate.op == circuit::Op::conjunction) {
            operation = multiply(a, b);
        } else if (gate.op == circuit::Op::parity) {
            operation = add(a, b);
        } else {
            operation = add(multiply(a, b), multiply(add(a, Polynomial{{}}), signal(gate.args[2])));
        }
        system.equations.push_back(add(Polynomial{{static_cast<Variable>(var)}}, operation));
    }
    system.equations.push_back(add(signal(graph.outputs.at(0)), Polynomial{{}}));
    return system;
}

circuit::Graph encode(const System& original) {
    circuit::Graph result(original.variables);
    result.outputs.push_back(1);
    std::map<Monomial, circuit::Signal> products;
    for (const auto& equation : original.equations) {
        enforce(result, equation, &products);
    }
    return result;
}

Trace elimlin(const System& original, const Limits& limits) {
    if (original.equations.size() > limits.rows || original.variables > limits.work) {
        Trace trace;
        trace.exhausted = true;
        return trace;
    }
    auto trace = Reducer(limits).run(original);
    // Partial source loading has no derivations. An empty trace still records the fallback.
    if (trace.rows.size() < original.equations.size()) {
        trace.rows.clear();
        trace.source_count = 0;
        trace.stored_terms = 0;
    }
    return trace;
}

void append_facts(circuit::Graph& graph, const Trace& trace) {
    for (const auto id : trace.facts) {
        enforce(graph, trace.rows.at(id).polynomial);
    }
}

void write_trace(const Trace& trace, std::size_t base_nodes, circuit::Signal base_output, std::ostream& out) {
    out << "p anf-trace 1 " << base_nodes << ' ' << base_output << ' ' << trace.source_count
        << ' ' << trace.rows.size() << ' ' << trace.facts.size() << '\n';
    for (const auto& row : trace.rows) {
        out << static_cast<unsigned>(row.rule) << ' ' << row.a << ' ' << row.b << ' ' << row.var
            << ' ' << row.polynomial.size();
        for (const auto& term : row.polynomial) {
            out << ' ' << term.size();
            for (const auto var : term) {
                out << ' ' << var;
            }
        }
        out << '\n';
    }
    for (const auto fact : trace.facts) {
        out << fact << '\n';
    }
}
}  // namespace anf
