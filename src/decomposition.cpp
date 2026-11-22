#include "decomposition.hpp"
#include "graph/scc.hpp"
#include "input_digest.hpp"

#include <algorithm>
#include <chrono>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <map>
#include <memory>
#include <optional>
#include <sstream>
#include <stdexcept>
#include <tuple>
#include <unordered_map>
#include <unistd.h>

namespace decomposition {
namespace {
using Clock = std::chrono::steady_clock;

struct SourceRow {
    bool parity;
    std::span<const int> literals;
};

std::vector<SourceRow> rows(const Cnf& input, std::span<const int> assumptions = {}) {
    std::vector<SourceRow> result;
    std::size_t start = 0;
    for (std::size_t i = 0; i < input.literals.size(); ++i) {
        if (!input.literals[i]) {
            result.push_back({false, std::span(input.literals).subspan(start, i - start)});
            start = i + 1;
        }
    }
    for (const auto& equation : input.xors) {
        result.push_back({true, equation});
    }
    for (const auto& assumption : assumptions) {
        result.push_back({false, std::span(&assumption, 1)});
    }
    return result;
}

std::vector<std::vector<std::size_t>> components(const std::vector<SourceRow>& source) {
    std::unordered_map<int, std::pair<int, std::size_t>> parent;
    const auto root = [&](int variable) {
        parent.try_emplace(variable, variable, 1);
        while (variable != parent.at(variable).first) {
            auto& next = parent.at(variable).first;
            next = parent.at(next).first;
            variable = next;
        }
        return variable;
    };
    for (const auto& row : source) {
        if (row.literals.empty()) {
            continue;
        }
        auto anchor = root(std::abs(row.literals.front()));
        for (const auto lit : row.literals.subspan(1)) {
            auto other = root(std::abs(lit));
            if (other == anchor) {
                continue;
            }
            if (parent.at(anchor).second < parent.at(other).second) {
                std::swap(anchor, other);
            }
            parent.at(anchor).second += parent.at(other).second;
            parent.at(other).first = anchor;
        }
    }
    std::map<int, std::vector<std::size_t>> grouped;
    for (std::size_t i = 0; i < source.size(); ++i) {
        const auto lits = source[i].literals;
        grouped[lits.empty() ? 0 : root(std::abs(lits.front()))].push_back(i);
    }
    std::vector<std::vector<std::size_t>> result;
    for (auto& [_, indices] : grouped) {
        result.push_back(std::move(indices));
    }
    std::ranges::stable_sort(result, {}, &std::vector<std::size_t>::size);
    return result;
}

struct Part {
    Cnf formula;
    std::vector<int> variables;
};

Part compact(const std::vector<SourceRow>& source, std::span<const std::size_t> indices) {
    Part out;
    for (const auto index : indices) {
        for (const auto lit : source[index].literals) {
            out.variables.push_back(std::abs(lit));
        }
    }
    std::ranges::sort(out.variables);
    const auto repeated = std::ranges::unique(out.variables);
    out.variables.erase(repeated.begin(), repeated.end());
    out.formula.variables = static_cast<int>(out.variables.size());
    for (const auto index : indices) {
        const auto& row = source[index];
        auto& dest = row.parity ? out.formula.xors.emplace_back() : out.formula.literals;
        for (const auto lit : row.literals) {
            const auto iter = std::ranges::lower_bound(out.variables, std::abs(lit));
            const int variable = static_cast<int>(iter - out.variables.begin()) + 1;
            dest.push_back(lit < 0 ? -variable : variable);
        }
        if (!row.parity) {
            dest.push_back(0);
        }
    }
    return out;
}

enum class State { falsified, open, satisfied };

State evaluate(const std::vector<SourceRow>& source, std::span<const std::int8_t> assignment) {
    bool any_open = false;
    for (const auto& row : source) {
        bool unexplored = false;
        bool value = false;
        for (const auto lit : row.literals) {
            const auto assigned = assignment[std::abs(lit)];
            if (!assigned) {
                unexplored = true;
            } else {
                const bool bit = (assigned > 0) == (lit > 0);
                value = row.parity ? value != bit : value || bit;
            }
        }
        if (!unexplored && !value) {
            return State::falsified;
        }
        any_open |= unexplored && (row.parity || !value);
    }
    return any_open ? State::open : State::satisfied;
}

enum class Kind { none, two_sat, horn, affine, bdd };
struct Attempt {
    int status = 0;
    Kind kind = Kind::none;
    std::vector<std::int8_t> values;
    int rup_unit = 0;
};

Attempt two_sat(const std::vector<SourceRow>& source, int variables) {
    if (std::ranges::any_of(source, [](const auto& row) { return row.parity || row.literals.size() > 2; })) {
        return {};
    }
    graph::Edges forward(2ULL * (variables + 1)), backward(forward.size());
    const auto code = [](int lit) { return 2U * std::abs(lit) + (lit < 0); };
    const auto edge = [&](auto a, auto b) {
        forward[a].push_back(b);
        backward[b].push_back(a);
    };
    for (const auto& [_, lits] : source) {
        if (lits.empty()) {
            return {20, Kind::two_sat, {}, 0};
        }
        const auto a = code(lits.front()), b = code(lits.back());
        edge(a ^ 1, b);
        edge(b ^ 1, a);
    }
    const auto scc = graph::strongly_connected(forward, backward);
    std::vector<std::int8_t> model(variables + 1);
    for (int var = 1; var <= variables; ++var) {
        const auto a = scc[2U * var], b = scc[2U * var + 1];
        if (a == b) {
            return {20, Kind::two_sat, {}, var};
        }
        model[var] = a > b ? 1 : -1;
    }
    return {10, Kind::two_sat, std::move(model)};
}

Attempt horn(const std::vector<SourceRow>& source, int variables) {
    if (std::ranges::any_of(source, [](const auto& row) {
            return row.parity || std::ranges::count_if(row.literals, [](int lit) { return lit > 0; }) > 1;
        })) {
        return {};
    }
    std::vector<std::vector<std::size_t>> uses(variables + 1);
    std::vector<std::size_t> pending(source.size());
    std::vector<int> heads(source.size());
    std::vector<std::int8_t> model(variables + 1, -1);
    std::vector<int> queue;
    const auto force = [&](int head) {
        if (head && model[head] < 0) {
            model[head] = 1;
            queue.push_back(head);
        }
        return head != 0;
    };
    for (std::size_t row = 0; row < source.size(); ++row) {
        for (const auto lit : source[row].literals) {
            if (lit < 0) {
                uses[-lit].push_back(row);
                ++pending[row];
            } else {
                heads[row] = lit;
            }
        }
        if (!pending[row] && !force(heads[row])) {
            return {20, Kind::horn, {}, 0};
        }
    }
    for (std::size_t next = 0; next < queue.size(); ++next) {
        for (const auto row : uses[queue[next]]) {
            if (!--pending[row] && !force(heads[row])) {
                return {20, Kind::horn, {}, 0};
            }
        }
    }
    return {10, Kind::horn, std::move(model)};
}

Attempt affine(const std::vector<SourceRow>& source, int variables) {
    if (std::ranges::any_of(source, [](const auto& row) { return !row.parity && row.literals.size() > 1; })) {
        return {};
    }
    std::vector<parity::Equation> equations;
    for (const auto& row : source) {
        equations.push_back(parity::normalize(row.literals));
    }
    parity::Stats stats;
    const auto matrices = parity::partition(equations, stats);
    if (stats.omitted) {
        return {};
    }
    std::vector<std::int8_t> model(variables + 1, -1);
    for (const auto& matrix : matrices) {
        const auto reduced = parity::reduce(matrix.rows, matrix.vars.size());
        if (reduced.inconsistent) {
            return {20, Kind::affine, {}, 0};
        }
        for (std::size_t i = 0; i < reduced.rank; ++i) {
            const auto& row = reduced.rows[i];
            for (std::size_t col = 0; col < matrix.vars.size(); ++col) {
                if (parity::bit(row.variables, col)) {
                    model[matrix.vars[col]] = row.rhs ? 1 : -1;
                    break;
                }
            }
        }
    }
    return {10, Kind::affine, std::move(model)};
}

struct LimitReached {};

Attempt bdd(const std::vector<SourceRow>& source, int variables,
            std::size_t& visits, Stats& stats) {
    if (variables > 14 || visits == 0) {
        return {};
    }
    using Node = std::tuple<int, std::size_t, std::size_t>;
    std::map<Node, std::size_t> unique;
    std::vector<Node> nodes(2);
    std::vector<std::int8_t> value(variables + 1);
    const auto construct = [&](const auto& recurse, int var) -> std::size_t {
        const auto cost = 1 + source.size();
        if (cost > visits || nodes.size() >= 100'000) {
            throw LimitReached{};
        }
        visits -= cost;
        const auto state = evaluate(source, value);
        if (state != State::open) {
            return state == State::satisfied;
        }
        value[var] = -1;
        const auto left = recurse(recurse, var + 1);
        value[var] = 1;
        const auto right = recurse(recurse, var + 1);
        value[var] = 0;
        if (left == right) {
            return left;
        }
        const Node node{var, left, right};
        const auto [id, fresh] = unique.try_emplace(node, nodes.size());
        if (fresh) {
            nodes.push_back(node);
        }
        return id->second;
    };
    std::size_t root;
    try {
        root = construct(construct, 1);
    } catch (const LimitReached&) {
        ++stats.bdd_budget_stops;
        return {};
    }
    stats.bdd_nodes += nodes.size() - 2;
    if (!root) {
        return {20, Kind::bdd, {}, 0};
    }
    std::ranges::fill(value, -1);
    while (root > 1) {
        const auto [var, left, right] = nodes[root];
        value[var] = left ? -1 : 1;
        root = left ? left : right;
    }
    return {10, Kind::bdd, std::move(value)};
}

Attempt specialized(const Cnf& formula, Mode mode, std::size_t& visits, Stats& stats) {
    const auto source = rows(formula);
    auto result = two_sat(source, formula.variables);
    if (!result.status) {
        result = horn(source, formula.variables);
    }
    if (!result.status) {
        result = affine(source, formula.variables);
    }
    if (!result.status && mode == Mode::symbolic) {
        result = bdd(source, formula.variables, visits, stats);
    }
    if (result.status == 10 && evaluate(source, result.values) != State::satisfied) {
        throw std::logic_error("specialized component model violates its input");
    }
    stats.two_sat += result.kind == Kind::two_sat;
    stats.horn += result.kind == Kind::horn;
    stats.affine += result.kind == Kind::affine;
    stats.bdd += result.kind == Kind::bdd;
    return result;
}

std::string serialize(const Cnf& formula) {
    std::ostringstream out;
    out << "p cnf " << formula.variables << ' '
        << std::ranges::count(formula.literals, 0) + formula.xors.size() << '\n';
    for (const auto lit : formula.literals) {
        if (lit) {
            out << lit << ' ';
        } else {
            out << "0\n";
        }
    }
    for (const auto& equation : formula.xors) {
        out << "x ";
        for (const auto lit : equation) {
            out << lit << ' ';
        }
        out << "0\n";
    }
    return out.str();
}

class Temporary {
public:
    Temporary() {
        path = (std::filesystem::temp_directory_path() / "hybrid-component-XXXXXX").string();
        const auto fd = mkstemp(path.data());
        if (fd < 0) {
            throw std::runtime_error("could not create temporary component proof");
        }
        close(fd);
    }
    ~Temporary() {
        std::error_code error;
        std::filesystem::remove(path, error);
    }
    std::string path;
};

void bundle(const SolveOptions& options, const Part& part, std::span<const std::size_t> indices,
            const std::string& proof) {
    if (options.digest.empty()) {
        throw std::logic_error("component certificate requires an original input digest");
    }
    std::ifstream body(proof, std::ios::binary);
    std::ofstream out(options.proof, std::ios::binary);
    if (!body) {
        throw std::runtime_error("missing component certificate body");
    }
    out.exceptions(std::ios::badbit | std::ios::failbit);
    const auto list = [&](std::string_view name, const auto& values) {
        out << name << ' ' << values.size();
        for (const auto value : values) {
            out << ' ' << value;
        }
        out << '\n';
    };
    out << "hybrid-component 1 " << options.digest << ' ' << unsigned(options.native) << '\n';
    list("assumptions", options.assumptions);
    list("rows", indices);
    list("variables", part.variables);
    std::array<char, 8192> bytes;
    while (body) {
        body.read(bytes.data(), bytes.size());
        out.write(bytes.data(), body.gcount());
    }
    if (body.bad()) {
        throw std::runtime_error("failed reading component certificate");
    }
    out.close();
}

}  // namespace

SolveResult solve(const Cnf& input, const SolveOptions& options, Mode mode, Stats& stats) {
    const auto start = Clock::now();
    const auto source = rows(input, options.assumptions);
    const auto groups = components(source);
    stats.parts = groups.size();
    const auto partitioned = Clock::now();
    SolveResult result{};
    result.algebra_seconds = std::chrono::duration<double>(partitioned - start).count();
    std::vector<int> witness;
    const auto prepare_witness = [&] {
        if (witness.empty()) {
            witness.resize(input.variables);
            for (int var = 1; var <= input.variables; ++var) {
                witness[var - 1] = -var;
            }
        }
    };
    std::unique_ptr<Temporary> temp;
    std::size_t remaining_bdd = 240'000;
    for (const auto& indices : groups) {
        const auto part = compact(source, indices);
        auto attempt = specialized(part.formula, mode, remaining_bdd, stats);
        const bool direct_proof = attempt.kind == Kind::two_sat || attempt.kind == Kind::horn;
        if (!attempt.status && groups.size() == 1) {
            ++stats.backend;
            auto fallback = solve_cnf(input, options);
            fallback.algebra_seconds += result.algebra_seconds;
            return fallback;
        }
        if (!attempt.status || (attempt.status == 20 && options.proof && !direct_proof)) {
            stats.certified_by_backend += attempt.status == 20 && options.proof;
            ++stats.backend;
            auto suboptions = options;
            suboptions.assumptions.clear();
            std::string digest;
            if (options.proof) {
                if (!temp) {
                    temp = std::make_unique<Temporary>();
                }
                suboptions.proof = temp->path.c_str();
                if (suboptions.hybrid_proof) {
                    digest = input_digest(serialize(part.formula));
                    suboptions.digest = digest;
                }
            }
            if (attempt.kind == Kind::affine && suboptions.hybrid_proof && suboptions.mode < parity::Mode::root) {
                suboptions.mode = parity::Mode::root;
            }
            const auto solved = solve_cnf(part.formula, suboptions);
            if (attempt.status && solved.status != attempt.status) {
                throw std::logic_error("specialized answer differed from its certificate solve");
            }
            attempt.status = solved.status;
            if (attempt.status == 10) {
                attempt.values.assign(part.formula.variables + 1, 0);
                for (const auto lit : solved.model) {
                    attempt.values[std::abs(lit)] = lit > 0 ? 1 : -1;
                }
            }
        } else if (attempt.status == 20 && options.proof) {
            if (!temp) {
                temp = std::make_unique<Temporary>();
            }
            std::ofstream out(temp->path);
            out.exceptions(std::ios::badbit | std::ios::failbit);
            if (attempt.rup_unit) {
                out << attempt.rup_unit << " 0\n";
            }
            out << "0\n";
            out.close();
        }
        if (attempt.status == 20 && options.proof) {
            bundle(options, part, indices, temp->path);
        }
        if (attempt.status != 10) {
            result.status = attempt.status;
            result.solve_seconds = std::chrono::duration<double>(Clock::now() - partitioned).count();
            return result;
        }
        prepare_witness();
        for (std::size_t local = 0; local < part.variables.size(); ++local) {
            const int var = part.variables[local];
            witness[var - 1] = attempt.values[local + 1] > 0 ? var : -var;
        }
    }
    if (options.proof) {
        std::ofstream out(options.proof, std::ios::binary);
        out.exceptions(std::ios::badbit | std::ios::failbit);
        out.close();
    }
    prepare_witness();
    result.status = 10;
    result.model = std::move(witness);
    result.solve_seconds = std::chrono::duration<double>(Clock::now() - partitioned).count();
    return result;
}

void log(std::ostream& out, const Stats& s) {
    out << "c component_stats parts=" << s.parts << " two_sat=" << s.two_sat << " horn=" << s.horn
        << " affine=" << s.affine << " bdd=" << s.bdd << " bdd_nodes=" << s.bdd_nodes
        << " bdd_budget_stops=" << s.bdd_budget_stops << " backend=" << s.backend
        << " certified_by_backend=" << s.certified_by_backend << '\n';
}

}  // namespace decomposition
