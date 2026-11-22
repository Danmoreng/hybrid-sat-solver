#include "algebra/anf.hpp"

#include <algorithm>
#include <charconv>
#include <cctype>
#include <cstdlib>
#include <limits>
#include <iterator>
#include <map>
#include <optional>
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

void enforce_signal(circuit::Graph& graph, circuit::Signal next) {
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

void enforce(circuit::Graph& graph, const Polynomial& equation,
             std::map<Monomial, circuit::Signal>* products = nullptr) {
    enforce_signal(graph, satisfied(graph, equation, products));
}

std::optional<Factorization> factor_rectangle(const Polynomial& equation, std::size_t index) {
    constexpr std::size_t max_side = 32;
    constexpr auto max_terms = (max_side + 1) * (max_side + 1);
    if (equation.size() < 4 || equation.size() > max_terms || equation.front().size() != 2) {
        return std::nullopt;
    }
    const auto start_left = equation.front()[0];
    const auto start_right = equation.front()[1];
    Monomial left, right;
    std::size_t edges = 0;
    for (const auto& term : equation) {
        if (term.size() != 2) {
            break;
        }
        ++edges;
        if (term[0] == start_left || term[1] == start_left) {
            right.push_back(term[0] == start_left ? term[1] : term[0]);
        }
        if (term[0] == start_right || term[1] == start_right) {
            left.push_back(term[0] == start_right ? term[1] : term[0]);
        }
    }
    if (left.size() < 2 || right.size() < 2 || left.size() > max_side || right.size() > max_side ||
        edges != left.size() * right.size()) {
        return std::nullopt;
    }
    std::ranges::sort(left);
    std::ranges::sort(right);
    if (std::ranges::any_of(left, [&](auto var) { return std::ranges::binary_search(right, var); })) {
        return std::nullopt;
    }
    const auto affine = [&](const Monomial& support, Variable opposite) {
        Polynomial polynomial;
        for (const auto var : support) {
            polynomial.push_back({var});
        }
        if (std::ranges::binary_search(equation, Monomial{opposite}, TermOrder{})) {
            polynomial.push_back({});
        }
        return polynomial;
    };
    Factorization result{index, affine(left, right.front()), affine(right, left.front())};
    if (multiply(result.left, result.right) != equation) {
        return std::nullopt;
    }
    return result;
}

struct Exhausted {};

class Reducer {
public:
    explicit Reducer(const Limits& limits)
        : limits_(limits), work_(limits.work), deadline_(std::chrono::steady_clock::now() + limits.time) {}

    Trace run(const System& system, Method method) {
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
            if (method >= Method::xl2) {
                expand(current, method);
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


    static Monomial support(const Polynomial& row) {
        Monomial vars;
        for (const auto& term : row) {
            vars.insert(vars.end(), term.begin(), term.end());
        }
        std::ranges::sort(vars);
        const auto repeated = std::ranges::unique(vars);
        vars.erase(repeated.begin(), repeated.end());
        return vars;
    }

    static Monomial merge(const Monomial& a, const Monomial& b, bool difference = false) {
        Monomial result;
        if (difference) {
            std::ranges::set_difference(a, b, std::back_inserter(result));
        } else {
            std::ranges::set_union(a, b, std::back_inserter(result));
        }
        return result;
    }

    static bool precedes(const Monomial& a, const Monomial& b, bool lex) {
        if (!lex) {
            return TermOrder{}(a, b);
        }
        auto x = a.begin(), y = b.begin();
        while (x != a.end() && y != b.end() && *x == *y) {
            ++x;
            ++y;
        }
        return x != a.end() && (y == b.end() || *x < *y);
    }

    static const Monomial& leading(const Polynomial& row, bool lex) {
        return *std::ranges::min_element(row, [lex](const auto& a, const auto& b) {
            return precedes(a, b, lex);
        });
    }

    std::optional<std::size_t> times(std::size_t id, Variable var, std::size_t degree) {
        const auto& original = polynomial(id);
        if (trace_.multiplications == limits_.multiplications || original.empty()) {
            return std::nullopt;
        }
        charge(original.size());
        if (std::ranges::any_of(original, [var, degree](const auto& term) {
            return term.size() + !std::ranges::binary_search(term, var) > degree;
        })) {
            return std::nullopt;
        }
        Polynomial result = multiply(original, Polynomial{{var}});
        ++trace_.multiplications;
        if (result == original) {
            return id;
        }
        return insert(std::move(result), Rule::multiply_var, id, 0, var);
    }

    std::optional<std::size_t> times(std::size_t id, const Monomial& vars, std::size_t degree) {
        for (const auto var : vars) {
            const auto step = times(id, var, degree);
            if (!step) {
                return std::nullopt;
            }
            id = *step;
        }
        return id;
    }

    void xl(std::span<const std::size_t> ids, const Monomial& variables,
            std::size_t degree, std::vector<std::size_t>& result) {
        for (const auto id : ids) {
            for (std::size_t column = 0; column < variables.size(); ++column) {
                const auto single = times(id, variables[column], degree);
                if (!single) {
                    continue;
                }
                if (*single != id && !polynomial(*single).empty()) {
                    result.push_back(*single);
                }
                if (degree == 3 && polynomial(id).front().size() < 2) {
                    for (std::size_t later = column + 1; later < variables.size(); ++later) {
                        if (const auto pair = times(*single, variables[later], degree);
                            pair && *pair != *single && !polynomial(*pair).empty()) {
                            result.push_back(*pair);
                        }
                    }
                }
            }
        }
    }

    void s_pair(std::size_t left, std::size_t right, bool lex, bool field,
                std::vector<std::size_t>& basis, std::vector<std::size_t>& result) {
        constexpr std::size_t degree = 3;
        const Monomial a = leading(polynomial(left), lex);
        std::optional<std::size_t> x, y;
        if (field) {
            x = times(left, static_cast<Variable>(right), degree);
            y = left;
        } else {
            const Monomial b = leading(polynomial(right), lex);
            const auto common = merge(a, b);
            if (common.size() > degree) {
                return;
            }
            x = times(left, merge(common, a, true), degree);
            y = times(right, merge(common, b, true), degree);
        }
        if (!x || !y) {
            return;
        }
        charge(polynomial(*x).size() + polynomial(*y).size());
        auto row = add(polynomial(*x), polynomial(*y));
        if (row.empty()) {
            return;
        }
        auto id = insert(std::move(row), Rule::add, *x, *y);
        for (unsigned step = 0; step < 8; ++step) {
            const Monomial lead = leading(polynomial(id), lex);
            bool progress = false;
            for (const auto pivot : basis) {
                const auto& key = leading(polynomial(pivot), lex);
                if (key.empty() || !std::ranges::includes(lead, key)) {
                    continue;
                }
                const auto aligned = times(pivot, merge(lead, key, true), degree);
                if (!aligned) {
                    continue;
                }
                charge(polynomial(id).size() + polynomial(*aligned).size());
                auto reduced = add(polynomial(id), polynomial(*aligned));
                if (reduced.empty()) {
                    return;
                }
                if (!precedes(lead, leading(reduced, lex), lex)) {
                    continue;
                }
                id = insert(std::move(reduced), Rule::add, id, *aligned);
                progress = true;
                break;
            }
            if (!progress) {
                break;
            }
        }
        if (std::ranges::none_of(basis, [&](const auto prior) { return polynomial(prior) == polynomial(id); })) {
            basis.push_back(id);
            result.push_back(id);
        }
    }

    void groebner(std::span<const std::size_t> ids, bool lex, std::vector<std::size_t>& result) {
        std::vector<std::size_t> basis(ids.begin(), ids.end());
        unsigned pairs = 0;
        for (std::size_t right = 0; right < basis.size() && pairs < 72 && basis.size() < 32; ++right) {
            const auto id = basis[right];
            const Monomial lead = leading(polynomial(id), lex);
            // Boolean field pairs implement the leading variable's idempotence.
            for (const auto var : lead) {
                s_pair(id, var, lex, true, basis, result);
            }
            for (std::size_t left = 0; left < right && pairs < 72 && basis.size() < 32; ++left, ++pairs) {
                s_pair(basis[left], id, lex, false, basis, result);
            }
        }
    }

    void expand(std::vector<std::size_t>& current, Method method) {
        constexpr std::size_t max_vars = 12, max_cones = 8, max_equations = 16;
        constexpr std::size_t bytes = 64 * 1024 * 1024;
        if (current.size() < 2 || current.size() > 256) {
            return;
        }
        const auto source_ids = current;
        const std::size_t degree = method == Method::xl2 ? 2 : 3;
        std::vector<Monomial> supports;
        for (const auto id : source_ids) {
            supports.push_back(support(polynomial(id)));
        }
        std::set<Monomial> seen;
        for (std::size_t seed = 0; seed < source_ids.size() && trace_.cones < max_cones &&
             trace_.multiplications < limits_.multiplications; ++seed) {
            const auto seed_degree = polynomial(source_ids[seed]).front().size();
            if (seed_degree < 2 || seed_degree > degree || supports[seed].size() > max_vars) {
                continue;
            }
            Monomial vars = supports[seed];
            std::vector<std::size_t> cone{source_ids[seed]};
            for (std::size_t i = 0; i < source_ids.size() && cone.size() < max_equations; ++i) {
                if (i == seed || polynomial(source_ids[i]).front().size() > degree ||
                    std::ranges::none_of(supports[i], [&](auto var) {
                    return std::ranges::binary_search(supports[seed], var);
                })) {
                    continue;
                }
                auto combined = merge(vars, supports[i]);
                if (combined.size() <= max_vars) {
                    vars = std::move(combined);
                    cone.push_back(source_ids[i]);
                }
            }
            if (cone.size() < 2 || !seen.insert(vars).second) {
                continue;
            }
            const auto n = vars.size();
            const std::size_t columns = 1 + n + (n * (n - 1)) / 2 +
                (degree == 2 || n < 3 ? 0 : (n * (n - 1) * (n - 2)) / 6);
            const auto forecast = (cone.size() + limits_.multiplications) * ((columns + 7) / 8) +
                limits_.rows * sizeof(Entry) + limits_.terms * (sizeof(Monomial) + sizeof(Variable) * limits_.maximum_degree);
            trace_.forecast_bytes = std::max(forecast, trace_.forecast_bytes);
            if (forecast > bytes) {
                return;
            }
            ++trace_.cones;
            if (method == Method::xl2 || method == Method::xl3) {
                xl(cone, vars, degree, current);
            } else {
                groebner(cone, method == Method::gb_lex, current);
            }
        }
    }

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

std::vector<Factorization> factor(const System& original) {
    std::vector<Factorization> factors;
    std::size_t work = 100'000;
    for (std::size_t i = 0; i < std::min(original.equations.size(), std::size_t{4096}); ++i) {
        const auto& row = original.equations[i];
        if (row.size() > work) {
            break;
        }
        work -= row.size();
        if (auto result = factor_rectangle(row, i)) {
            factors.push_back(std::move(*result));
        }
    }
    return factors;
}

circuit::Graph encode(const System& original, std::span<const Factorization> factors) {
    circuit::Graph result(original.variables);
    result.outputs.push_back(1);
    std::map<Monomial, circuit::Signal> products;
    auto factor = factors.begin();
    for (std::size_t i = 0; i < original.equations.size(); ++i) {
        if (factor != factors.end() && factor->equation == i) {
            const auto left = satisfied(result, factor->left, nullptr);
            const auto right = satisfied(result, factor->right, nullptr);
            const auto both_nonzero = result.add(circuit::Op::conjunction, left ^ 1, right ^ 1);
            enforce_signal(result, both_nonzero ^ 1);
            ++factor;
        } else {
            enforce(result, original.equations[i], &products);
        }
    }
    return result;
}

Trace derive(const System& original, Method method, const Limits& limits) {
    if (original.equations.size() > limits.rows || original.variables > limits.work) {
        Trace trace;
        trace.exhausted = true;
        return trace;
    }
    auto trace = Reducer(limits).run(original, method);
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

void write_factors(std::span<const Factorization> factors, std::ostream& out) {
    out << "p anf-factor 1 " << factors.size() << '\n';
    for (const auto& [equation, left, right] : factors) {
        out << equation;
        for (const auto* side : {&left, &right}) {
            out << ' ' << side->size();
            for (const auto& term : *side) {
                out << ' ' << (term.empty() ? 0 : term.front());
            }
        }
        out << '\n';
    }
}
}  // namespace anf
