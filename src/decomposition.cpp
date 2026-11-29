#include "decomposition.hpp"
#include "circuit/recover.hpp"
#include "graph/scc.hpp"
#include "input_digest.hpp"

#include <algorithm>
#include <bit>
#include <chrono>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <functional>
#include <map>
#include <memory>
#include <numeric>
#include <limits>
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

template<bool omit_variable = false>
std::vector<std::vector<std::size_t>> components(const std::vector<SourceRow>& source, int ignored = 0) {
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
        int anchor = 0;
        for (const auto lit : row.literals) {
            const int variable = std::abs(lit);
            if constexpr (omit_variable) {
                if (variable == ignored) {
                    continue;
                }
            }
            auto other = root(variable);
            if (!anchor) {
                anchor = other;
                continue;
            }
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
        if constexpr (omit_variable) {
            const auto first = std::ranges::find_if(lits, [ignored](int lit) { return std::abs(lit) != ignored; });
            if (first != lits.end()) {
                grouped[root(std::abs(*first))].push_back(i);
            }
        } else {
            grouped[lits.empty() ? 0 : root(std::abs(lits.front()))].push_back(i);
        }
    }
    std::vector<std::vector<std::size_t>> result;
    for (auto& [_, indices] : grouped) {
        result.push_back(std::move(indices));
    }
    std::ranges::stable_sort(result, {}, &std::vector<std::size_t>::size);
    return result;
}

int find_separator(const std::vector<SourceRow>& source, std::span<const std::int8_t> fixed, Stats& stats) {
    if (source.size() < 24 || source.size() > 20'000 || fixed.size() > 24'001) {
        return 0;
    }
    std::vector<std::pair<std::size_t, int>> occurrences(fixed.size());
    std::size_t total = 0;
    for (const auto& row : source) {
        total += row.literals.size();
        if (total > 120'000) {
            return 0;
        }
        for (const int lit : row.literals) {
            const auto variable = std::abs(lit);
            if (!fixed[variable]) {
                auto& entry = occurrences[variable];
                ++entry.first;
                entry.second = variable;
            }
        }
    }
    const auto end = occurrences.begin() + std::min<std::size_t>(8, occurrences.size());
    std::partial_sort(occurrences.begin(), end, occurrences.end(), std::greater{});
    std::size_t best = source.size() * 4 / 5 + 1;
    int separator = 0;
    for (auto it = occurrences.begin(); it != end && it->first >= 2; ++it) {
        ++stats.separator_candidates;
        const auto candidate = components<true>(source, it->second);
        if (candidate.size() >= 2 && candidate[candidate.size() - 2].size() >= 8 &&
            candidate.back().size() < best) {
            best = candidate.back().size();
            separator = it->second;
        }
    }
    return separator;
}

Cnf condition(int variables, const std::vector<SourceRow>& source, std::span<const std::int8_t> fixed) {
    Cnf residual{variables, {}, {}};
    std::vector<int> open;
    for (const auto& row : source) {
        open.clear();
        bool truth = false;
        for (const int lit : row.literals) {
            const auto value = fixed[std::abs(lit)];
            if (!value) {
                open.push_back(lit);
            } else {
                const bool satisfied = (lit > 0) == (value > 0);
                truth = row.parity ? truth != satisfied : truth || satisfied;
            }
        }
        if (row.parity && !open.empty()) {
            if (truth) {
                open.front() = -open.front();
            }
            residual.xors.push_back(open);
        } else if (!truth) {
            residual.literals.insert(residual.literals.end(), open.begin(), open.end());
            residual.literals.push_back(0);
        }
    }
    return residual;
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

enum class Kind { none, two_sat, horn, affine, bdd, frontier };
struct Attempt {
    int status = 0;
    Kind kind = Kind::none;
    std::vector<std::int8_t> values;
    int rup_unit = 0;
    std::vector<int> frontier_order{};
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

constexpr std::size_t frontier_max_width = 12;

std::vector<int> frontier_positions(int variables, std::span<const int> order) {
    std::vector<int> position(variables + 1);
    if (order.empty()) {
        std::iota(position.begin(), position.end(), 0);
    } else {
        for (int rank = 1; rank <= variables; ++rank) {
            position[order[rank - 1]] = rank;
        }
    }
    return position;
}

struct FrontierEstimate {
    std::size_t width = 0;
    std::size_t states = 0;
    std::size_t work = 0;
    std::size_t checker_work = 0;
};

FrontierEstimate estimate_frontier(const std::vector<SourceRow>& source, int variables,
                                   std::span<const int> order, std::size_t checker_source_work) {
    const auto position = frontier_positions(variables, order);
    std::vector<int> last(variables + 1);
    std::vector<std::size_t> ending(variables + 1), expired(variables + 1);
    FrontierEstimate result{.checker_work = checker_source_work};
    for (const auto& row : source) {
        int end = 0;
        for (const auto literal : row.literals) {
            end = std::max(end, position[std::abs(literal)]);
        }
        ++ending[end];
        result.work += row.literals.size();
        for (const auto literal : row.literals) {
            auto& bound = last[position[std::abs(literal)]];
            bound = std::max(bound, end);
        }
    }
    std::size_t width = 0;
    for (int rank = 1; rank <= variables; ++rank) {
        if (last[rank] > rank) {
            ++expired[last[rank]];
        }
        const auto prior_width = width;
        width -= expired[rank];
        width += last[rank] > rank;
        result.width = std::max(result.width, width);
        if (prior_width <= frontier_max_width && width <= frontier_max_width) {
            const auto choices = std::size_t{2} << prior_width;
            result.states += std::size_t{1} << width;
            result.work += choices * (1 + width + ending[rank]);
            // Estimate the reverse checker's factor lookups. Replay enforces its own exact cap.
            result.checker_work += choices * (1 + prior_width) * (1 + ending[rank]);
        }
    }
    return result;
}

std::optional<std::vector<int>> choose_frontier_order(const std::vector<SourceRow>& source, int variables,
                                       std::size_t limit, std::size_t& ordering_work, Stats& stats) {
    if (variables < 4 || variables > 8192 || source.size() > 50'000 || !limit) {
        return std::vector<int>{};
    }
    const auto spend = [&](std::size_t cost) {
        if (cost > ordering_work) return false;
        ordering_work -= cost;
        return true;
    };
    const auto start = Clock::now();
    std::size_t occurrences = 0;
    std::size_t checker_source_work = 0;
    for (const auto& row : source) {
        occurrences += row.literals.size();
        if (row.literals.empty() || row.literals.size() > 2 * (frontier_max_width + 1) ||
            occurrences > 64'000 || !spend(1 + row.literals.size())) {
            return std::vector<int>{};
        }
        // Measure scopes once. Signed duplicates keep their place in the actual formula.
        std::array<int, 2 * (frontier_max_width + 1)> scope{};
        const auto used = std::ranges::transform(row.literals, scope.begin(),
                                                  [](int lit) { return std::abs(lit); }).out;
        std::sort(scope.begin(), used);
        const auto width = std::unique(scope.begin(), used) - scope.begin();
        checker_source_work += row.literals.size() * (std::size_t{1} << width);
    }
    const auto estimate_cost = 2 * occurrences + source.size() + 4 * variables;
    if (!spend(estimate_cost)) return std::vector<int>{};
    ++stats.frontier_orders;
    const auto numeric = estimate_frontier(source, variables, {}, checker_source_work);
    stats.frontier_numeric_width = std::max(stats.frontier_numeric_width, numeric.width);
    auto best = numeric;
    std::vector<int> selected;
    const auto admissible = [limit](const FrontierEstimate& estimate) {
        return estimate.width <= frontier_max_width && estimate.work <= limit &&
               estimate.checker_work <= 25'000'000;
    };
    const auto score = [](const FrontierEstimate& estimate) {
        return estimate.work + estimate.checker_work / 8;
    };
    if ((numeric.width > 3 || !admissible(numeric)) && spend(4 * estimate_cost)) {
        std::vector<std::vector<std::size_t>> incident(variables + 1);
        std::vector<int> source_order;
        source_order.reserve(variables);
        for (std::size_t index = 0; index < source.size(); ++index) {
            for (const auto literal : source[index].literals) {
                const int var = std::abs(literal);
                if (incident[var].empty()) source_order.push_back(var);
                incident[var].push_back(index);
            }
        }
        for (int var = 1; var <= variables; ++var) {
            if (incident[var].empty()) source_order.push_back(var);
        }
        const auto consider = [&](const std::vector<int>& candidate) {
            ++stats.frontier_orders;
            const auto estimate = estimate_frontier(source, variables, candidate, checker_source_work);
            if (admissible(estimate) && (!admissible(best) || score(estimate) < score(best))) {
                best = estimate;
                selected = candidate;
            }
        };
        consider(source_order);
        const int seed = *std::ranges::min_element(source_order, {}, [&](int var) { return incident[var].size(); });
        std::vector<int> breadth;
        breadth.reserve(variables);
        std::vector<bool> seen_var(variables + 1), seen_row(source.size());
        const auto visit = [&](int var) {
            if (!seen_var[var]) {
                seen_var[var] = true;
                breadth.push_back(var);
            }
        };
        std::size_t next = 0;
        const auto expand = [&](int component_seed) {
            visit(component_seed);
            while (next < breadth.size()) {
                const auto var = breadth[next++];
                for (const auto index : incident[var]) {
                    if (seen_row[index]) continue;
                    seen_row[index] = true;
                    for (const auto literal : source[index].literals) visit(std::abs(literal));
                }
            }
        };
        expand(seed);
        for (const int component_seed : source_order) expand(component_seed);
        consider(breadth);
        std::ranges::reverse(breadth);
        consider(breadth);
    }
    stats.frontier_reordered += !selected.empty();
    stats.frontier_estimated_width = std::max(stats.frontier_estimated_width, best.width);
    if (admissible(best)) stats.frontier_estimated_states += best.states;
    stats.frontier_checker_estimate += best.checker_work;
    stats.frontier_order_us += std::chrono::duration_cast<std::chrono::microseconds>(Clock::now() - start).count();
    if (!admissible(best)) return std::nullopt;
    return selected;
}

Attempt frontier_dp(const std::vector<SourceRow>& source, int variables, std::size_t& work, Stats& stats,
                    std::span<const int> order = {}) {
    if (variables > 8192 || source.size() > 50'000 || work == 0) {
        return {};
    }
    constexpr auto absent = std::numeric_limits<std::uint16_t>::max();
    std::vector<std::vector<const SourceRow*>> ending(variables + 1);
    std::vector<int> last(variables + 1);
    const auto position = order.empty() ? std::vector<int>{} : frontier_positions(variables, order);
    const auto rank = [&](int lit) { return position.empty() ? std::abs(lit) : position[std::abs(lit)]; };
    for (const auto& row : source) {
        if (row.literals.empty()) {
            return {20, Kind::frontier, {}, 0};
        }
        std::size_t bound = row.literals.size();
        if (bound > 2 * (frontier_max_width + 1) || bound > work) {
            ++stats.frontier_budget_stops;
            return {};
        }
        work -= bound;
        int end = 0;
        for (const int lit : row.literals) {
            end = std::max(end, rank(lit));
        }
        ending[end].push_back(&row);
        for (const int lit : row.literals) {
            auto& seen = last[rank(lit)];
            seen = std::max(seen, end);
        }
    }
    struct Test {
        unsigned positive = 0, negative = 0;
        bool parity = false, rhs = true;

        bool holds(unsigned value) const {
            return parity ? ((std::popcount(value & positive) & 1) == rhs)
                          : ((value & positive) || (~value & negative));
        }
    };
    std::vector<int> live;
    std::vector<std::vector<std::uint16_t>> routes(variables + 1);
    routes[0].push_back(0);
    for (int var = 1; var <= variables; ++var) {
        const std::size_t bit = live.size();
        live.push_back(var);
        std::vector<unsigned> keep;
        for (std::size_t i = 0; i < live.size(); ++i) {
            if (last[live[i]] > var) {
                keep.push_back(i);
            }
        }
        const auto& previous = routes[var - 1];
        const std::size_t cost = 2 * previous.size() * (1 + keep.size() + ending[var].size());
        if (keep.size() > frontier_max_width || cost > work) {
            ++stats.frontier_budget_stops;
            return {};
        }
        work -= cost;
        stats.frontier_width = std::max(stats.frontier_width, keep.size());
        std::vector<Test> tests;
        tests.reserve(ending[var].size());
        for (const auto* row : ending[var]) {
            Test next;
            next.parity = row->parity;
            for (const int lit : row->literals) {
                const auto pos = std::ranges::lower_bound(live, rank(lit)) - live.begin();
                const auto mask = 1U << pos;
                if (next.parity) {
                    next.positive ^= mask;
                    next.rhs ^= lit < 0;
                } else {
                    (lit > 0 ? next.positive : next.negative) |= mask;
                }
            }
            tests.push_back(next);
        }
        auto& following = routes[var];
        following.resize(1U << keep.size(), absent);
        stats.frontier_states += following.size();
        bool reachable = false;
        for (unsigned prior = 0; prior < previous.size(); ++prior) {
            if (previous[prior] == absent) {
                continue;
            }
            for (unsigned value = 0; value < 2; ++value) {
                const unsigned mask = prior | (value << bit);
                if (std::ranges::any_of(tests, [mask](const auto& test) { return !test.holds(mask); })) {
                    continue;
                }
                unsigned index = 0;
                for (std::size_t i = 0; i < keep.size(); ++i) {
                    index |= ((mask >> keep[i]) & 1U) << i;
                }
                following[index] = static_cast<std::uint16_t>(2U * prior + value);
                reachable = true;
            }
        }
        if (!reachable) {
            return {20, Kind::frontier, {}, 0};
        }
        for (std::size_t i = 0; i < keep.size(); ++i) {
            live[i] = live[keep[i]];
        }
        live.resize(keep.size());
    }
    std::vector<std::int8_t> model(variables + 1);
    unsigned index = 0;
    for (int var = variables; var > 0; --var) {
        const auto choice = routes[var][index];
        model[order.empty() ? var : order[var - 1]] = choice & 1 ? 1 : -1;
        index = choice >> 1;
    }
    return {10, Kind::frontier, std::move(model), 0};
}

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

Attempt specialized(const Cnf& formula, Mode mode, std::size_t& visits, std::size_t& width_work,
                    std::size_t& ordering_work, Stats& stats) {
    const auto source = rows(formula);
    auto result = two_sat(source, formula.variables);
    if (!result.status) {
        result = horn(source, formula.variables);
    }
    if (!result.status) {
        result = affine(source, formula.variables);
    }
    const bool frontier = mode == Mode::frontier || mode == Mode::frontier_ordered;
    if (!result.status && frontier) {
        std::optional<std::vector<int>> order{std::in_place};
        if (mode == Mode::frontier_ordered) {
            order = choose_frontier_order(source, formula.variables, width_work, ordering_work, stats);
        }
        if (order) {
            result = frontier_dp(source, formula.variables, width_work, stats, *order);
            if (result.status == 20) result.frontier_order = std::move(*order);
        } else {
            ++stats.frontier_preflight_stops;
        }
    }
    if (!result.status && (mode == Mode::symbolic || frontier)) {
        result = bdd(source, formula.variables, visits, stats);
    }
    if (result.status == 10 && evaluate(source, result.values) != State::satisfied) {
        throw std::logic_error("specialized component model violates its input");
    }
    stats.two_sat += result.kind == Kind::two_sat;
    stats.horn += result.kind == Kind::horn;
    stats.affine += result.kind == Kind::affine;
    stats.bdd += result.kind == Kind::bdd;
    stats.frontier += result.kind == Kind::frontier;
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

Cnf normalized_component(const Cnf& formula) {
    std::vector<std::vector<int>> clauses;
    Cnf canonical{formula.variables, {}, {}};
    for (const auto& row : rows(formula)) {
        if (row.parity) {
            auto equation = parity::normalize(row.literals);
            if (!equation.rhs) {
                if (equation.vars.empty()) continue;
                equation.vars.front() = -equation.vars.front();
            }
            canonical.xors.push_back(std::move(equation.vars));
        } else {
            std::vector<int> literals(row.literals.begin(), row.literals.end());
            std::ranges::sort(literals, [](int left, int right) {
                return std::pair{std::abs(left), left} < std::pair{std::abs(right), right};
            });
            if (std::ranges::adjacent_find(literals, [](int left, int right) { return left == -right; }) !=
                literals.end()) {
                continue;
            }
            const auto repeated = std::ranges::unique(literals);
            literals.erase(repeated.begin(), repeated.end());
            clauses.push_back(std::move(literals));
        }
    }
    const auto normalize_rows = [](auto& sequence) {
        std::ranges::sort(sequence);
        const auto duplicates = std::ranges::unique(sequence);
        sequence.erase(duplicates.begin(), duplicates.end());
    };
    normalize_rows(clauses);
    normalize_rows(canonical.xors);
    for (const auto& clause : clauses) {
        canonical.literals.insert(canonical.literals.end(), clause.begin(), clause.end());
        canonical.literals.push_back(0);
    }
    return canonical;
}

class ModelCache {
public:
    explicit ModelCache(bool normalized) : normalized_(normalized) {}

    std::string key(const Cnf& formula) const {
        if (formula.variables < 2 || formula.variables > 128) {
            return {};
        }
        auto size = formula.literals.size();
        for (const auto& equation : formula.xors) {
            size += equation.size() + 1;
        }
        if (size > 4096) return {};
        return normalized_ ? serialize(normalized_component(formula)) : serialize(formula);
    }

    const std::vector<std::int8_t>* find(const std::string& key) const {
        if (const auto it = models_.find(key); it != models_.end()) {
            return &it->second;
        }
        return nullptr;
    }

    std::size_t insert(std::string key, const Cnf& formula, const std::vector<std::int8_t>& model) {
        const auto bytes = key.size() + model.size();
        if (models_.size() >= 512 || bytes > remaining_) {
            return 0;
        }
        if (evaluate(rows(formula), model) != State::satisfied) {
            throw std::logic_error("cached component model violates its scoped input");
        }
        if (!models_.emplace(std::move(key), model).second) {
            throw std::logic_error("duplicate admission into the component model cache");
        }
        remaining_ -= bytes;
        return bytes;
    }

private:
    bool normalized_;
    std::size_t remaining_ = 8 * 1024 * 1024;
    std::unordered_map<std::string, std::vector<std::int8_t>> models_;
};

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

void copy_body(std::ostream& out, const std::string& path) {
    std::ifstream body(path, std::ios::binary);
    if (!body) {
        throw std::runtime_error("missing component certificate body");
    }
    std::array<char, 8192> bytes;
    while (body) {
        body.read(bytes.data(), bytes.size());
        out.write(bytes.data(), body.gcount());
    }
    if (body.bad()) {
        throw std::runtime_error("failed reading component certificate");
    }
}

void bundle(const SolveOptions& options, const Part& part, std::span<const std::size_t> indices,
            const std::string& proof) {
    if (options.digest.empty()) {
        throw std::logic_error("component certificate requires an original input digest");
    }
    std::ofstream out(options.proof, std::ios::binary);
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
    copy_body(out, proof);
    out.close();
}

void branch_header(std::ostream& out, const SolveOptions& options) {
    if (options.digest.empty()) {
        throw std::logic_error("branch certificate requires an original input digest");
    }
    out << "hybrid-branches 1 " << options.digest << ' ' << unsigned(options.native) << '\n';
    out << "assumptions " << options.assumptions.size();
    for (const int lit : options.assumptions) {
        out << ' ' << lit;
    }
    out << '\n';
}

void branch_bundle(const SolveOptions& options, std::span<const int> variables,
                   std::span<const std::unique_ptr<Temporary>> proofs) {
    std::ofstream out(options.proof, std::ios::binary);
    out.exceptions(std::ios::badbit | std::ios::failbit);
    branch_header(out, options);
    std::size_t leaf = 0;
    const auto write = [&](const auto& recurse, std::size_t depth) -> void {
        if (depth == variables.size()) {
            const auto& path = proofs[leaf++]->path;
            out << "leaf " << std::filesystem::file_size(path) << '\n';
            copy_body(out, path);
            return;
        }
        out << "split " << variables[depth] << '\n';
        recurse(recurse, depth + 1);
        recurse(recurse, depth + 1);
    };
    write(write, 0);
    out.close();
}

int swap_literal(int lit, int a, int b) {
    if (std::abs(lit) == a) {
        return lit > 0 ? b : -b;
    }
    if (std::abs(lit) == std::abs(b)) {
        return (lit > 0) == (b > 0) ? a : -a;
    }
    return lit;
}

std::vector<std::pair<int, int>> signed_swaps(const Cnf& input, const std::vector<SourceRow>& source, Stats& stats) {
    if (input.variables > 8192 || source.size() > 4000 || input.literals.size() > 24'000) {
        return {};
    }
    std::vector<std::array<std::size_t, 2>> occurrences(input.variables + 1);
    std::vector<std::vector<int>> canonical;
    canonical.reserve(source.size());
    for (const auto& row : source) {
        auto& clause = canonical.emplace_back(row.literals.begin(), row.literals.end());
        std::ranges::sort(clause);
        for (const int lit : clause) {
            ++occurrences[std::abs(lit)][lit < 0];
        }
    }
    std::ranges::sort(canonical);
    std::vector<std::pair<std::size_t, int>> variables;
    for (int var = 1; var <= input.variables; ++var) {
        const auto total = occurrences[var][0] + occurrences[var][1];
        if (total >= 2) {
            variables.emplace_back(total, var);
        }
    }
    const auto count = std::min<std::size_t>(24, variables.size());
    std::partial_sort(variables.begin(), variables.begin() + count, variables.end(), std::greater{});
    auto check = [&](int a, int b) {
        ++stats.symmetry_candidates;
        auto image = canonical;
        for (auto& clause : image) {
            bool different = false;
            for (int& lit : clause) {
                const int moved = swap_literal(lit, a, b);
                different |= moved != lit;
                lit = moved;
            }
            if (different) {
                std::ranges::sort(clause);
            }
        }
        std::ranges::sort(image);
        return image == canonical;
    };
    std::vector<std::pair<int, int>> pairs;
    std::vector<bool> used(input.variables + 1);
    for (std::size_t i = 0; i < count && pairs.size() < 8 && stats.symmetry_candidates < 16; ++i) {
        const int a = variables[i].second;
        if (used[a]) {
            continue;
        }
        for (std::size_t j = i + 1; j < count && stats.symmetry_candidates < 16 && !used[a]; ++j) {
            const int b = variables[j].second;
            if (used[b] || variables[i].first != variables[j].first) {
                continue;
            }
            for (const bool invert : {false, true}) {
                if (stats.symmetry_candidates < 16 &&
                    occurrences[a][0] == occurrences[b][invert] && occurrences[a][1] == occurrences[b][!invert] &&
                    check(a, invert ? -b : b)) {
                    pairs.emplace_back(a, invert ? -b : b);
                    used[a] = used[b] = true;
                    break;
                }
            }
        }
    }
    return pairs;
}

SolveResult solve_symmetry(const Cnf& input, const std::vector<SourceRow>& source,
                           const SolveOptions& options, Stats& stats, Clock::time_point start) {
    const auto pairs = options.native ? std::vector<std::pair<int, int>>{} : signed_swaps(input, source, stats);
    stats.symmetry_pairs = pairs.size();
    if (pairs.empty()) {
        const auto detected = Clock::now();
        auto result = solve_cnf(input, options);
        result.algebra_seconds += std::chrono::duration<double>(detected - start).count();
        return result;
    }
    auto strengthened = input;
    for (const int lit : options.assumptions) {
        strengthened.literals.insert(strengthened.literals.end(), {lit, 0});
    }
    for (const auto [a, b] : pairs) {
        strengthened.literals.insert(strengthened.literals.end(), {-a, b, 0});
    }
    auto scoped = options;
    scoped.assumptions.clear();
    std::unique_ptr<Temporary> proof;
    std::string digest;
    if (options.proof) {
        proof = std::make_unique<Temporary>();
        scoped.proof = proof->path.c_str();
        digest = input_digest(serialize(strengthened));
        scoped.digest = digest;
    }
    const auto detected = Clock::now();
    auto result = solve_cnf(strengthened, scoped);
    result.algebra_seconds += std::chrono::duration<double>(detected - start).count();
    if (options.proof && (result.status == 10 || result.status == 20)) {
        const auto packaging = Clock::now();
        std::ofstream out(options.proof, std::ios::binary);
        out.exceptions(std::ios::badbit | std::ios::failbit);
        if (result.status == 20) {
            out << "hybrid-symmetry 1 " << options.digest << "\nassumptions " << options.assumptions.size();
            for (const int lit : options.assumptions) {
                out << ' ' << lit;
            }
            out << "\npairs " << pairs.size() << '\n';
            for (const auto [a, b] : pairs) {
                out << a << ' ' << b << '\n';
            }
            copy_body(out, proof->path);
        }
        out.close();
        result.solve_seconds += std::chrono::duration<double>(Clock::now() - packaging).count();
    }
    return result;
}

bool satisfied_by(const SourceRow& row, std::span<const int> model) {
    bool value = false;
    for (const int lit : row.literals) {
        if (model[std::abs(lit) - 1] == lit) {
            if (!row.parity) {
                return true;
            }
            value = !value;
        }
    }
    return value;
}

bool supports_plain_session(const Cnf& input, const SolveOptions& options) {
    return !options.native && input.xors.empty() &&
        options.mode == parity::Mode::off && options.affine == parity::AffineMode::off &&
        options.recovery_phases.empty() &&
        (!options.local_search || options.local_search == LocalSearch::backend ||
                                 options.local_search == LocalSearch::disabled);
}

SolveResult solve_abstraction(const Cnf& input, const std::vector<SourceRow>& source,
                              const SolveOptions& options, Stats& stats, Clock::time_point start, Mode mode) {
    SearchStats rounds;
    const bool rebuild = mode == Mode::abstraction_rebuild;
    const bool session_eligible = mode != Mode::abstraction && supports_plain_session(input, options);
    std::vector<std::size_t> selected;
    if (input.variables <= 32'768 && source.size() >= 128 && source.size() <= 40'000 &&
        input.literals.size() <= 600'000) {
        for (std::size_t i = 0; i < source.size(); ++i) {
            if (source[i].parity || source[i].literals.size() <= 8) {
                selected.push_back(i);
            }
        }
    }
    const auto chosen = Clock::now();
    const auto setup = std::chrono::duration<double>(chosen - start).count();
    if (selected.size() >= 2 && selected.size() * 5 <= source.size() * 3) {
        auto scoped = options;
        scoped.assumptions.clear();
        constexpr std::int64_t conflicts = 6000;
        scoped.conflict_limit = scoped.conflict_limit > 0 ? std::min(scoped.conflict_limit, conflicts) : conflicts;
        std::unique_ptr<Temporary> proof;
        const auto solve_cold = [&](const Part& part) {
            auto certified = scoped;
            std::string digest;
            if (options.proof) {
                if (!proof) proof = std::make_unique<Temporary>();
                certified.proof = proof->path.c_str();
                if (certified.hybrid_proof) {
                    digest = input_digest(serialize(part.formula));
                    certified.digest = digest;
                }
            }
            return solve_cnf(part.formula, certified);
        };
        std::optional<PlainCnfSession> session;
        std::vector<int> feed;
        std::size_t loaded = 0;
        // The synthetic user-scope rows stay in selected for certificates. Keep them
        // out of the permanent session database and pass them as assumptions instead.
        const auto original_rows = source.size() - options.assumptions.size();
        const auto append = [&](std::span<const std::size_t> indices) {
            if (!session_eligible) return;
            for (const auto index : indices) {
                if (index >= original_rows) continue;
                const auto literals = source[index].literals;
                feed.insert(feed.end(), literals.begin(), literals.end());
                feed.push_back(0);
            }
        };
        append(selected);
        std::vector<bool> included(source.size());
        for (const auto index : selected) {
            included[index] = true;
        }
        for (unsigned round = 0; round < 4; ++round) {
            ++stats.abstraction_rounds;
            stats.abstraction_rows = selected.size();
            Part part;
            SolveResult result{};
            if (session_eligible) {
                if (!session || rebuild) {
                    session.emplace(input.variables, options.assumptions, scoped.disable_chronological_backtracking(),
                                    scoped.local_search == LocalSearch::disabled, scoped.backend_trace);
                    ++stats.abstraction_sessions;
                    loaded = 0;
                }
                const auto new_clauses = std::span<const int>(feed).subspan(loaded);
                session->add_clauses(new_clauses);
                stats.abstraction_clauses_loaded += std::ranges::count(new_clauses, 0);
                loaded = feed.size();
                result = session->query({}, scoped.conflict_limit);
                rounds += result.search;
                if (result.status == 20 && options.proof) {
                    // The discovered contradiction is scoped. Produce the existing proof
                    // for exactly the selected source rows on a fresh certified solver.
                    ++stats.abstraction_certificate_replays;
                    part = compact(source, selected);
                    result = solve_cold(part);
                    rounds += result.search;
                    if (result.status == 10) {
                        throw std::logic_error("incremental abstraction refuted a satisfiable certified subset");
                    }
                    if (!result.status) break;
                }
            } else {
                part = compact(source, selected);
                result = solve_cold(part);
                rounds += result.search;
            }
            if (result.status == 20) {
                if (options.proof) bundle(options, part, selected, proof->path);
                return {20, {}, setup, 0, std::chrono::duration<double>(Clock::now() - chosen).count(),
                        0, result.xor_stats, rounds};
            }
            if (result.status != 10) break;
            std::vector<int> witness;
            if (session_eligible) {
                witness = std::move(result.model);
            } else {
                witness.resize(input.variables);
                for (int var = 1; var <= input.variables; ++var) {
                    witness[var - 1] = -var;
                }
                for (const int lit : result.model) {
                    const int var = part.variables[std::abs(lit) - 1];
                    witness[var - 1] = lit > 0 ? var : -var;
                }
            }
            std::vector<std::size_t> violated;
            for (std::size_t i = 0; i < source.size(); ++i) {
                if (satisfied_by(source[i], witness)) {
                    continue;
                }
                if (included[i]) {
                    throw std::logic_error("abstraction model violates its selected source rows");
                }
                violated.push_back(i);
                if (violated.size() >= 128) {
                    break;
                }
            }
            if (violated.empty()) {
                if (options.proof) {
                    std::ofstream out(options.proof, std::ios::binary);
                    out.exceptions(std::ios::badbit | std::ios::failbit);
                    out.close();
                }
                return {10, std::move(witness), setup, 0,
                        std::chrono::duration<double>(Clock::now() - chosen).count(), 0, result.xor_stats, rounds};
            }
            if (round == 3 || (selected.size() + violated.size()) * 5 > source.size() * 4) {
                break;
            }
            stats.refinement_rows += violated.size();
            append(violated);
            selected.insert(selected.end(), violated.begin(), violated.end());
            std::ranges::sort(selected);
            for (const auto index : violated) {
                included[index] = true;
            }
        }
        ++stats.abstraction_fallbacks;
    }
    const auto fallback = Clock::now();
    auto result = solve_cnf(input, options);
    result.search += rounds;
    result.algebra_seconds += setup;
    result.solve_seconds += std::chrono::duration<double>(fallback - chosen).count();
    return result;
}

struct Propagation {
    std::size_t fixed = 0;
    bool contradiction = false;
};

Propagation propagate(const std::vector<SourceRow>& source, std::span<std::int8_t> values,
                      std::size_t& work, unsigned passes) {
    std::size_t forced = 0;
    for (unsigned pass = 0; pass < passes; ++pass) {
        const auto before = forced;
        for (const auto& row : source) {
            const auto cost = row.literals.size() + 1;
            if (cost > work) {
                work = 0;
                return {forced, false};
            }
            work -= cost;
            bool truth = false;
            int open = 0;
            bool several = false;
            for (const int lit : row.literals) {
                const auto value = values[std::abs(lit)];
                if (!value) {
                    several |= open != 0;
                    open = lit;
                } else {
                    const bool holds = (lit > 0) == (value > 0);
                    truth = row.parity ? (truth != holds) : (truth || holds);
                }
            }
            if (several || (!row.parity && truth)) {
                continue;
            }
            if (!open) {
                if (!truth) {
                    return {forced, true};
                }
                continue;
            }
            const bool positive = (open > 0) != truth;
            values[std::abs(open)] = positive ? 1 : -1;
            ++forced;
        }
        if (forced == before) {
            break;
        }
    }
    return {forced, false};
}

std::size_t lookahead(const std::vector<SourceRow>& source, std::span<const std::int8_t> fixed,
                      int decision, std::size_t& work) {
    std::vector<std::int8_t> values(fixed.begin(), fixed.end());
    values[std::abs(decision)] = decision > 0 ? 1 : -1;
    const auto result = propagate(source, values, work, 3);
    return result.fixed + (result.contradiction ? values.size() : 0);
}

std::array<int, 2> cube_variables(const std::vector<SourceRow>& source, std::span<const std::int8_t> fixed,
                                  Stats& stats) {
    std::vector<std::array<std::size_t, 2>> incidence(fixed.size());
    std::size_t cells = 0;
    for (const auto& row : source) {
        cells += row.literals.size();
        if (cells > 120'000) {
            return {};
        }
        for (const int lit : row.literals) {
            const int var = std::abs(lit);
            if (!fixed[var]) {
                ++incidence[var][lit < 0];
            }
        }
    }
    std::vector<std::pair<std::size_t, int>> candidates;
    for (std::size_t var = 1; var < incidence.size(); ++var) {
        const auto [positive, negative] = incidence[var];
        const auto balanced = std::min(positive, negative);
        if (balanced >= 2 && balanced * 20 >= source.size()) {
            candidates.emplace_back(balanced, static_cast<int>(var));
        }
    }
    const auto count = std::min<std::size_t>(8, candidates.size());
    if (count < 2) {
        return {};
    }
    std::partial_sort(candidates.begin(), candidates.begin() + count, candidates.end(), std::greater{});
    std::vector<std::tuple<std::size_t, std::size_t, int>> scores;
    std::size_t work = 300'000;
    for (std::size_t i = 0; i < count; ++i) {
        const auto [balanced, var] = candidates[i];
        std::size_t benefit = 0;
        if (work) {
            const auto negative = lookahead(source, fixed, -var, work);
            const auto positive = lookahead(source, fixed, var, work);
            benefit = std::min(negative, positive);
            stats.cube_probes += 2;
        }
        scores.emplace_back(benefit, balanced, var);
    }
    std::ranges::sort(scores, std::greater{});
    return {std::get<2>(scores[0]), std::get<2>(scores[1])};
}

std::optional<std::vector<std::int8_t>> scoped_values(int variables, std::span<const int> assumptions) {
    std::vector<std::int8_t> fixed(variables + 1);
    for (const int lit : assumptions) {
        const int var = std::abs(lit);
        const std::int8_t value = lit > 0 ? 1 : -1;
        if (fixed[var] == -value) {
            return std::nullopt;
        }
        fixed[var] = value;
    }
    return fixed;
}

void lift_conditioned(const std::vector<SourceRow>& source, std::span<const std::int8_t> fixed,
                      std::vector<int>& model) {
    if (fixed.size() != model.size() + 1) {
        throw std::logic_error("conditioned solver returned an incomplete model");
    }
    std::vector<std::int8_t> assignment(fixed.begin(), fixed.end());
    for (auto& lit : model) {
        const int var = std::abs(lit);
        if (fixed[var]) {
            lit = fixed[var] > 0 ? var : -var;
        } else {
            assignment[var] = lit > 0 ? 1 : -1;
        }
    }
    if (evaluate(source, assignment) != State::satisfied) {
        throw std::logic_error("conditioned SAT model violates the scoped original");
    }
}

std::array<int, 2> set_cube(std::array<int, 2> cuts, unsigned leaf, std::span<std::int8_t> fixed) {
    const std::array scope{leaf & 2 ? cuts[0] : -cuts[0], leaf & 1 ? cuts[1] : -cuts[1]};
    for (const int lit : scope) fixed[std::abs(lit)] = lit > 0 ? 1 : -1;
    return scope;
}

SolveResult solve_session_cubes(const Cnf& input, const std::vector<SourceRow>& source, const SolveOptions& options,
                               Stats& stats, Clock::time_point start, Clock::time_point partitioned,
                               std::array<int, 2> cuts, std::span<std::int8_t> fixed, bool rebuild) {
    constexpr std::int64_t leaf_cap = 12'000;
    constexpr unsigned leaf_count = 4;
    const bool limited = options.conflict_limit > 0;
    std::int64_t remaining = limited ? options.conflict_limit : leaf_cap * leaf_count;
    const std::int64_t reserve = limited ? std::max<std::int64_t>(1, remaining / 4) : 0;
    auto replay = options;
    replay.assumptions.clear();
    std::optional<PlainCnfSession> session;
    SearchStats work;
    const auto charge = [&](const SolveResult& result) {
        work += result.search;
        remaining = result.search.conflicts < 0 ? 0 : std::max<std::int64_t>(0, remaining - result.search.conflicts);
    };
    const auto allowance = [&] { return std::min(leaf_cap, std::max<std::int64_t>(0, remaining - reserve)); };
    const auto finish = [&](SolveResult result) {
        result.search = work;
        result.algebra_seconds += std::chrono::duration<double>(partitioned - start).count();
        return result;
    };
    unsigned closed = 0;
    for (; closed < leaf_count && allowance(); ++closed) {
        const auto assumptions = set_cube(cuts, closed, fixed);
        if (!session || rebuild) {
            session.emplace(input.variables, options.assumptions, options.disable_chronological_backtracking(),
                            options.local_search == LocalSearch::disabled, options.backend_trace);
            session->add_clauses(input.literals);
            ++stats.cube_sessions;
        }
        ++stats.cube_leaves;
        auto result = session->query(assumptions, allowance());
        charge(result);
        if (!result.status) break;
        if (result.status == 10) {
            const auto holds = [&](int lit) { return result.model[std::abs(lit) - 1] == lit; };
            if (!std::ranges::all_of(assumptions, holds) || !std::ranges::all_of(options.assumptions, holds)) {
                throw std::logic_error("incremental cube model violates an assumption");
            }
            lift_conditioned(source, fixed, result.model);
            if (options.proof) {
                std::ofstream out(options.proof, std::ios::binary);
                out.exceptions(std::ios::badbit | std::ios::failbit);
                out.close();
            }
            result.load_seconds = 0;
            result.model_seconds = 0;
            result.solve_seconds = std::chrono::duration<double>(Clock::now() - partitioned).count();
            return finish(std::move(result));
        }
    }
    if (closed == leaf_count) {
        std::array<std::unique_ptr<Temporary>, leaf_count> proofs;
        unsigned certified = options.proof ? 0 : leaf_count;
        for (; certified < leaf_count && allowance(); ++certified) {
            set_cube(cuts, certified, fixed);
            const auto residual = condition(input.variables, source, fixed);
            proofs[certified] = std::make_unique<Temporary>();
            replay.proof = proofs[certified]->path.c_str();
            replay.conflict_limit = allowance();
            std::string digest;
            if (replay.hybrid_proof) {
                digest = input_digest(serialize(residual));
                replay.digest = digest;
            }
            const auto result = solve_cnf(residual, replay);
            ++stats.cube_replay_leaves;
            charge(result);
            if (result.status == 10) {
                throw std::logic_error("incremental cube refuted a satisfiable certified residual");
            }
            if (!result.status) break;
        }
        if (certified == leaf_count) {
            if (options.proof) branch_bundle(options, cuts, proofs);
            return finish({20, {}, 0, 0, std::chrono::duration<double>(Clock::now() - partitioned).count(), 0, {}});
        }
    }
    ++stats.cube_fallbacks;
    const auto prepared = Clock::now();
    if (limited && !remaining) {
        return finish({0, {}, 0, 0, std::chrono::duration<double>(prepared - partitioned).count(), 0, {}});
    }
    auto complete = options;
    complete.conflict_limit = limited ? remaining : 0;
    SolveResult result{};
    if (session && !rebuild && !options.proof) {
        ++stats.cube_reused_fallbacks;
        result = session->query({}, complete.conflict_limit);
        if (result.status == 10 && (!satisfies_cnf(input, result.model) ||
            !std::ranges::all_of(options.assumptions, [&](int lit) { return result.model[std::abs(lit) - 1] == lit; }))) {
            throw std::logic_error("reused cube fallback returned an invalid scoped model");
        }
    } else {
        result = solve_cnf(input, complete);
    }
    charge(result);
    result.solve_seconds += std::chrono::duration<double>(prepared - partitioned).count();
    return finish(std::move(result));
}

SolveResult solve_cubes(const Cnf& input, const std::vector<SourceRow>& source,
                       const SolveOptions& options, Stats& stats, Clock::time_point start,
                       std::array<int, 2> selected = {}, Mode mode = Mode::cubes) {
    SearchStats leaves;
    std::optional<Clock::time_point> branch_start;
    if (input.variables <= 24'000 && source.size() >= 24 && source.size() <= 20'000) {
        auto scoped_assignment = scoped_values(input.variables, options.assumptions);
        if (scoped_assignment) {
            auto& fixed = *scoped_assignment;
            const auto cuts = selected.front() ? selected : cube_variables(source, fixed, stats);
            if (cuts.front()) {
                stats.cube_first = cuts[0];
                stats.cube_second = cuts[1];
                const auto partitioned = Clock::now();
                if (mode != Mode::cubes && supports_plain_session(input, options)) {
                    return solve_session_cubes(input, source, options, stats, start, partitioned,
                                               cuts, fixed, mode == Mode::cubes_rebuild);
                }
                branch_start = partitioned;
                auto scoped = options;
                scoped.assumptions.clear();
                const std::int64_t budget = selected.front() ? 65'000 : 12'000;
                scoped.conflict_limit = scoped.conflict_limit > 0 ? std::min(scoped.conflict_limit, budget) : budget;
                std::array<std::unique_ptr<Temporary>, 4> proofs;
                for (unsigned leaf = 0; leaf < proofs.size(); ++leaf) {
                    set_cube(cuts, leaf, fixed);
                    const auto residual = condition(input.variables, source, fixed);
                    std::string digest;
                    if (options.proof) {
                        proofs[leaf] = std::make_unique<Temporary>();
                        scoped.proof = proofs[leaf]->path.c_str();
                        if (scoped.hybrid_proof) {
                            digest = input_digest(serialize(residual));
                            scoped.digest = digest;
                        }
                    }
                    ++stats.cube_leaves;
                    auto result = solve_cnf(residual, scoped);
                    leaves += result.search;
                    const auto setup = std::chrono::duration<double>(partitioned - start).count();
                    if (result.status == 10) {
                        lift_conditioned(source, fixed, result.model);
                        if (options.proof) {
                            std::ofstream out(options.proof, std::ios::binary);
                            out.exceptions(std::ios::badbit | std::ios::failbit);
                            out.close();
                        }
                        return {10, std::move(result.model), setup, 0,
                                std::chrono::duration<double>(Clock::now() - partitioned).count(), 0, result.xor_stats, leaves};
                    }
                    if (result.status == 20 && leaf + 1 == proofs.size()) {
                        if (options.proof) {
                            branch_bundle(options, cuts, proofs);
                        }
                        return {20, {}, setup, 0, std::chrono::duration<double>(Clock::now() - partitioned).count(),
                                0, result.xor_stats, leaves};
                    }
                    if (result.status != 20) {
                        ++stats.cube_fallbacks;
                        break;
                    }
                }
            }
        }
    }
    const auto prepared = Clock::now();
    auto result = solve_cnf(input, options);
    result.search += leaves;
    const auto partitioned = branch_start.value_or(prepared);
    result.algebra_seconds += std::chrono::duration<double>(partitioned - start).count();
    result.solve_seconds += std::chrono::duration<double>(prepared - partitioned).count();
    return result;
}

std::optional<SolveResult> solve_separator(const Cnf& input, const std::vector<SourceRow>& source,
                                           const SolveOptions& options, Stats& stats, Clock::time_point start) {
    if (input.variables > 24'000) {
        return std::nullopt;
    }
    auto scoped_assignment = scoped_values(input.variables, options.assumptions);
    if (!scoped_assignment) {
        return std::nullopt;
    }
    auto& fixed = *scoped_assignment;
    const int split = find_separator(source, fixed, stats);
    if (!split) {
        return std::nullopt;
    }
    stats.separator = split;
    const auto partitioned = Clock::now();
    SolveResult result{};
    result.algebra_seconds = std::chrono::duration<double>(partitioned - start).count();
    auto scoped = options;
    scoped.assumptions.clear();
    std::array<std::unique_ptr<Temporary>, 2> proofs;
    bool all_unsat = true;
    for (std::size_t i = 0; i < proofs.size(); ++i) {
        fixed[split] = i == 0 ? -1 : 1;
        const auto residual = condition(input.variables, source, fixed);
        std::string digest;
        if (options.proof) {
            proofs[i] = std::make_unique<Temporary>();
            scoped.proof = proofs[i]->path.c_str();
            digest = input_digest(serialize(residual));
            scoped.digest = digest;
        }
        ++stats.conditioned_branches;
        auto branch = solve(residual, scoped, Mode::symbolic, stats);
        result.search += branch.search;
        if (branch.status == 10) {
            lift_conditioned(source, fixed, branch.model);
            result.status = 10;
            result.model = std::move(branch.model);
            if (options.proof) {
                std::ofstream out(options.proof, std::ios::binary);
                out.exceptions(std::ios::badbit | std::ios::failbit);
                out.close();
            }
            break;
        }
        all_unsat &= branch.status == 20;
    }
    if (result.status != 10 && all_unsat) {
        result.status = 20;
        if (options.proof) {
            branch_bundle(options, std::array{split}, proofs);
        }
    }
    result.solve_seconds = std::chrono::duration<double>(Clock::now() - partitioned).count();
    return result;
}

SolveResult solve_components(const Cnf& input, const std::vector<SourceRow>& source,
                             const std::vector<std::vector<std::size_t>>& groups,
                             const SolveOptions& options, Mode mode, Stats& stats, Clock::time_point start) {
    if (mode == Mode::separator) {
        if (groups.size() == 1) {
            if (auto result = solve_separator(input, source, options, stats, start)) {
                return std::move(*result);
            }
        }
        mode = Mode::symbolic;
    }
    std::optional<ModelCache> cache;
    const bool normalized_cache = mode == Mode::cached_normalized;
    if (mode == Mode::cached || normalized_cache) {
        if (groups.size() > 1) {
            cache.emplace(normalized_cache);
        }
        mode = Mode::symbolic;
    }
    stats.parts += groups.size();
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
    std::size_t remaining_frontier = 2'000'000;
    std::size_t remaining_ordering = 1'000'000;
    for (const auto& indices : groups) {
        const auto part = compact(source, indices);
        auto key = cache ? cache->key(part.formula) : std::string{};
        const auto hit = key.empty() ? nullptr : cache->find(key);
        if (hit && normalized_cache && evaluate(rows(part.formula), *hit) != State::satisfied) {
            throw std::logic_error("normalized cache model violates the scoped component");
        }
        stats.cache_hits += hit != nullptr;
        stats.cache_misses += !hit && !key.empty();
        auto attempt = hit ? Attempt{10, Kind::none, *hit}
                           : specialized(part.formula, mode, remaining_bdd, remaining_frontier, remaining_ordering, stats);
        const bool direct_proof = attempt.kind == Kind::two_sat || attempt.kind == Kind::horn ||
            attempt.kind == Kind::frontier;
        if (!attempt.status && groups.size() == 1) {
            ++stats.backend;
            auto fallback = solve_cnf(input, options);
            fallback.search += result.search;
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
            result.search += solved.search;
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
            if (attempt.kind == Kind::frontier) {
                const bool ordered = !attempt.frontier_order.empty();
                out << "hybrid-frontier " << (ordered ? 2 : 1) << ' '
                    << input_digest(serialize(part.formula)) << '\n';
                if (ordered) {
                    out << "order " << attempt.frontier_order.size();
                    for (const int var : attempt.frontier_order) out << ' ' << var;
                    out << '\n';
                }
            } else {
                if (attempt.rup_unit) {
                    out << attempt.rup_unit << " 0\n";
                }
                out << "0\n";
            }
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
        if (!hit && !key.empty()) {
            const auto bytes = cache->insert(std::move(key), part.formula, attempt.values);
            stats.cache_entries += bytes != 0;
            stats.cache_payload_bytes += bytes;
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

std::optional<SolveResult> repartition_conditioned(const Cnf& input, const std::vector<SourceRow>& source,
                                                  std::size_t previous_parts, const SolveOptions& options,
                                                  Stats& stats, Clock::time_point start) {
    if (!supports_plain_session(input, options) || options.conflict_limit > 0 ||
        input.variables > 24'000 || source.size() < 24 || source.size() > 50'000 ||
        input.literals.size() > 250'000 ||
        std::ranges::none_of(source, [](const SourceRow& row) { return row.literals.size() == 1; })) {
        return std::nullopt;
    }
    auto fixed = scoped_values(input.variables, options.assumptions);
    if (!fixed) return std::nullopt;
    constexpr std::size_t limit = 300'000;
    std::size_t work = limit;
    const auto propagation = propagate(source, *fixed, work, 6);
    stats.conditioned_fixed += propagation.fixed;
    stats.conditioned_work += limit - work;
    stats.conditioned_initial_parts = previous_parts;
    if (propagation.contradiction) {
        ++stats.conditioned_fallbacks;
        return std::nullopt;
    }
    if (!work || (!propagation.fixed && options.assumptions.empty())) return std::nullopt;
    const auto residual = condition(input.variables, source, *fixed);
    const auto simplified = rows(residual);
    const auto groups = components(simplified);
    stats.conditioned_residual_parts = groups.size();
    if (groups.size() <= previous_parts) return std::nullopt;

    auto scoped = options;
    scoped.assumptions.clear();
    scoped.proof = nullptr;
    auto result = solve_components(residual, simplified, groups, scoped, Mode::cached_normalized, stats, start);
    if (result.status == 10) {
        lift_conditioned(source, *fixed, result.model);
        if (options.proof) {
            std::ofstream out(options.proof, std::ios::binary);
            out.exceptions(std::ios::badbit | std::ios::failbit);
            out.close();
        }
        return result;
    }
    if (result.status == 20 && !options.proof) return result;
    // The derived units were used without a proof trace. Certify any conflict
    // against the original scoped query before returning UNSAT.
    ++stats.conditioned_fallbacks;
    const auto fallback = Clock::now();
    auto complete = solve_cnf(input, options);
    complete.search += result.search;
    complete.algebra_seconds += result.algebra_seconds;
    complete.solve_seconds += std::chrono::duration<double>(fallback - start).count() - result.algebra_seconds;
    return complete;
}

// Exploration and certificate replay share this allowance. A caller's conflict
// limit also covers the complete fallback, which receives the reserved work.
struct ConditionalBudget {
    explicit ConditionalBudget(std::int64_t requested)
        : limited(requested > 0), remaining(limited ? requested : 24'000),
          reserve(limited ? std::max<std::int64_t>(1, requested / 4) : 0) {}

    std::int64_t probe_limit() const { return std::min<std::int64_t>(3000, std::max<std::int64_t>(0, remaining - reserve)); }

    void charge(const SolveResult& result) {
        search += result.search;
        remaining = result.search.conflicts < 0 ? 0 : std::max<std::int64_t>(0, remaining - result.search.conflicts);
    }

    bool limited;
    std::int64_t remaining, reserve;
    SearchStats search;
};

bool certify_tree(const Cnf& input, const std::vector<SourceRow>& source, const SolveOptions& options,
                  std::span<const int> tree, ConditionalBudget& budget, std::size_t& certified) {
    if (tree.empty() || !tree.front()) return false;
    auto assignment = scoped_values(input.variables, options.assumptions);
    if (!assignment) return false;
    auto& fixed = *assignment;
    auto scoped = options;
    scoped.assumptions.clear();
    Temporary output;
    std::ofstream out(output.path, std::ios::binary);
    out.exceptions(std::ios::badbit | std::ios::failbit);
    branch_header(out, options);
    std::size_t index = 0, proof_bytes = 0;
    const auto write = [&](const auto& recurse, unsigned depth) -> bool {
        if (index >= tree.size()) throw std::logic_error("incomplete split tree");
        const int var = tree[index++];
        if (var) {
            if (depth >= 6 || fixed[var]) throw std::logic_error("invalid split tree scope");
            out << "split " << var << '\n';
            fixed[var] = -1;
            if (!recurse(recurse, depth + 1)) return false;
            fixed[var] = 1;
            const bool positive = recurse(recurse, depth + 1);
            fixed[var] = 0;
            return positive;
        }
        if (!budget.probe_limit()) return false;
        const auto residual = condition(input.variables, source, fixed);
        Temporary proof;
        scoped.proof = proof.path.c_str();
        scoped.conflict_limit = budget.probe_limit();
        const auto digest = scoped.hybrid_proof ? input_digest(serialize(residual)) : std::string{};
        scoped.digest = digest;
        const auto result = solve_cnf(residual, scoped);
        budget.charge(result);
        if (result.status == 10) throw std::logic_error("a closed leaf has a satisfiable residual");
        if (!result.status) return false;
        const auto bytes = std::filesystem::file_size(proof.path);
        if (bytes > 16 * 1024 * 1024 - proof_bytes) return false;
        proof_bytes += bytes;
        out << "leaf " << bytes << '\n';
        copy_body(out, proof.path);
        ++certified;
        return true;
    };
    if (!write(write, 0)) return false;
    if (index != tree.size()) throw std::logic_error("trailing internal split tree");
    out.close();
    std::ofstream final(options.proof, std::ios::binary);
    final.exceptions(std::ios::badbit | std::ios::failbit);
    copy_body(final, output.path);
    final.close();
    return true;
}

SolveResult finish_conditional(const Cnf& input, const SolveOptions& options, ConditionalBudget& budget,
                               Clock::time_point start, PlainCnfSession* resume = nullptr) {
    const auto fallback = Clock::now();
    if (budget.limited && !budget.remaining) {
        return {0, {}, std::chrono::duration<double>(fallback - start).count(), 0, 0, 0, {}, budget.search};
    }
    auto scoped = options;
    scoped.conflict_limit = budget.limited ? budget.remaining : 0;
    auto result = resume && !options.proof ? resume->query({}, scoped.conflict_limit) : solve_cnf(input, scoped);
    if (result.status == 10 && resume && !options.proof && (!satisfies_cnf(input, result.model) ||
        !std::ranges::all_of(options.assumptions, [&](int lit) { return result.model[std::abs(lit) - 1] == lit; }))) {
        throw std::logic_error("conditional fallback returned an invalid original witness");
    }
    result.search += budget.search;
    result.algebra_seconds += std::chrono::duration<double>(fallback - start).count();
    return result;
}

int adaptive_split(const std::vector<SourceRow>& source, std::span<const std::int8_t> fixed,
                   std::size_t& work, Stats& stats) {
    std::vector<std::array<unsigned, 2>> occurrences(fixed.size());
    for (const auto& row : source) {
        const auto cost = 1 + row.literals.size();
        if (cost > work) {
            work = 0;
            return 0;
        }
        work -= cost;
        for (const int lit : row.literals) ++occurrences[std::abs(lit)][lit < 0];
    }
    std::vector<std::pair<unsigned, int>> candidates;
    for (std::size_t var = 1; var < occurrences.size(); ++var) {
        const auto [positive, negative] = occurrences[var];
        if (!fixed[var] && positive && negative) {
            candidates.emplace_back(std::min(positive, negative), static_cast<int>(var));
        }
    }
    const auto end = candidates.begin() + std::min<std::size_t>(4, candidates.size());
    std::partial_sort(candidates.begin(), end, candidates.end(), std::greater{});
    std::tuple<bool, std::size_t, unsigned, int> best{};
    for (auto it = candidates.begin(); it != end && work; ++it) {
        const auto [occurrences, var] = *it;
        const auto low = lookahead(source, fixed, -var, work);
        const auto high = lookahead(source, fixed, var, work);
        stats.adaptive_probes += 2;
        if (!work) break;
        const bool closes = std::max(low, high) >= fixed.size();
        const auto guaranteed = std::min(low, high);
        if (closes || guaranteed >= 2) {
            best = std::max(best, std::tuple{closes, guaranteed, occurrences, var});
        }
    }
    return std::get<3>(best);
}

Attempt small_residual(const Cnf& residual, const std::vector<SourceRow>& source, Stats& stats) {
    if (residual.literals.size() > 3072) return {};
    const auto groups = components(source);
    std::vector<std::int8_t> model(residual.variables + 1, -1);
    for (const auto& indices : groups) {
        const auto part = compact(source, indices);
        const auto local = rows(part.formula);
        auto result = two_sat(local, part.formula.variables);
        if (!result.status) result = horn(local, part.formula.variables);
        if (!result.status && part.formula.variables <= 96 && part.formula.literals.size() <= 1200) {
            // Fully encoded small AND circuits use the existing one-word evaluator.
            // The recovery API validates a returned witness against every residual clause.
            circuit::RecoveryStats recovered;
            if (auto packed = circuit::recover_witness(part.formula, circuit::Recovery::word, recovered)) {
                ++stats.adaptive_packed;
                result.status = 10;
                result.values.resize(part.formula.variables + 1);
                for (const int lit : *packed) result.values[std::abs(lit)] = lit > 0 ? 1 : -1;
            }
        }
        if (result.status != 10) return result;
        for (std::size_t i = 0; i < part.variables.size(); ++i) model[part.variables[i]] = result.values[i + 1];
    }
    return {10, Kind::none, std::move(model)};
}

SolveResult solve_adaptive_cubes(const Cnf& input, const std::vector<SourceRow>& source,
                                 const SolveOptions& options, Stats& stats, Clock::time_point start) {
    ConditionalBudget budget(options.conflict_limit);
    const auto base = scoped_values(input.variables, options.assumptions);
    if (!supports_plain_session(input, options) || !base || input.variables > 24'000 ||
        source.size() < 24 || source.size() > 20'000 || input.literals.size() > 120'000) {
        return finish_conditional(input, options, budget, start);
    }
    constexpr std::size_t analysis_cap = 600'000;
    std::size_t work = analysis_cap;
    std::vector<int> path, tree, witness;
    std::optional<PlainCnfSession> session;
    const auto close = [&] {
        ++stats.adaptive_closed;
        tree.push_back(0);
        return 20;
    };
    const auto visit = [&](const auto& recurse, std::vector<std::int8_t> fixed, unsigned depth) -> int {
        if (++stats.adaptive_nodes > 31 || !work || !budget.probe_limit()) return 0;
        if (propagate(source, fixed, work, 3).contradiction) return close();
        if (!work) return 0;
        const auto residual = condition(input.variables, source, fixed);
        const auto simplified = rows(residual);
        if (depth > 0) {
            const auto specialized = small_residual(residual, simplified, stats);
            if (specialized.status) {
                ++stats.adaptive_specialists;
                if (specialized.status == 20) return close();
                witness.clear();
                for (int var = 1; var <= input.variables; ++var) {
                    witness.push_back(specialized.values[var] > 0 ? var : -var);
                }
                lift_conditioned(source, fixed, witness);
                return 10;
            }
        }
        const int split = depth < 4 ? adaptive_split(simplified, fixed, work, stats) : 0;
        if (split) {
            ++stats.adaptive_splits;
            tree.push_back(split);
            for (int value : {-1, 1}) {
                fixed[split] = value;
                path.push_back(value * split);
                const int status = recurse(recurse, fixed, depth + 1);
                path.pop_back();
                if (status != 20) return status;
            }
            return 20;
        }
        if (!depth || !work) return 0;
        if (!session) {
            session.emplace(input.variables, options.assumptions, options.disable_chronological_backtracking(),
                            options.local_search == LocalSearch::disabled, options.backend_trace);
            session->add_clauses(input.literals);
        }
        auto result = session->query(path, budget.probe_limit());
        budget.charge(result);
        if (result.status == 20) return close();
        if (result.status == 10) {
            witness = std::move(result.model);
            lift_conditioned(source, fixed, witness);
        }
        return result.status;
    };
    const int status = visit(visit, *base, 0);
    stats.adaptive_work += analysis_cap - work;
    if (status == 10 && options.proof) {
        std::ofstream out(options.proof, std::ios::binary);
        out.exceptions(std::ios::badbit | std::ios::failbit);
        out.close();
    }
    if (status == 10 || (status == 20 && (!options.proof ||
        certify_tree(input, source, options, tree, budget, stats.adaptive_replay)))) {
        return {status, std::move(witness), 0, 0, std::chrono::duration<double>(Clock::now() - start).count(),
                0, {}, budget.search};
    }
    ++stats.adaptive_fallbacks;
    return finish_conditional(input, options, budget, start, session ? &*session : nullptr);
}

enum class ResidualClass { horn = 1, two_sat = 2 };

struct DeletionBackdoor {
    ResidualClass target;
    std::vector<int> variables;
};

std::optional<DeletionBackdoor> find_backdoor(const std::vector<SourceRow>& clauses, int variables, Stats& stats) {
    constexpr std::size_t work_cap = 750'000;
    constexpr std::size_t node_cap = 2000;
    std::vector<bool> removed(variables + 1);
    std::vector<int> path;
    std::size_t work = work_cap;
    const auto search = [&](const auto& recurse, ResidualClass target, unsigned remaining) -> bool {
        if (!work || stats.backdoor_nodes >= node_cap) return false;
        ++stats.backdoor_nodes;
        const std::size_t arity = target == ResidualClass::horn ? 2 : 3;
        for (const auto& row : clauses) {
            const auto cost = 1 + row.literals.size();
            if (cost > work) {
                work = 0;
                return false;
            }
            work -= cost;
            std::array<int, 3> obstruction{};
            std::size_t used = 0;
            for (const int lit : row.literals) {
                if (!removed[std::abs(lit)] && (target != ResidualClass::horn || lit > 0)) {
                    obstruction[used++] = std::abs(lit);
                    if (used == arity) break;
                }
            }
            if (used != arity) continue;
            if (!remaining) return false;
            for (std::size_t i = 0; i < used; ++i) {
                const int variable = obstruction[i];
                removed[variable] = true;
                path.push_back(variable);
                if (recurse(recurse, target, remaining - 1)) return true;
                path.pop_back();
                removed[variable] = false;
            }
            return false;
        }
        return true;
    };
    for (unsigned width = 0; width <= 6 && work && stats.backdoor_nodes < node_cap; ++width) {
        for (const auto target : {ResidualClass::horn, ResidualClass::two_sat}) {
            if (search(search, target, width)) {
                stats.backdoor_work += work_cap - work;
                return DeletionBackdoor{target, std::move(path)};
            }
        }
    }
    stats.backdoor_work += work_cap - work;
    return std::nullopt;
}

void write_backdoor_proof(const SolveOptions& options, const DeletionBackdoor& backdoor) {
    if (options.digest.empty()) throw std::logic_error("backdoor certificate requires an original input digest");
    std::ofstream out(options.proof, std::ios::binary);
    out.exceptions(std::ios::badbit | std::ios::failbit);
    const auto target = backdoor.target == ResidualClass::horn ? "horn" : "2sat";
    out << "hybrid-backdoor 1 " << options.digest << ' ' << target << '\n';
    out << "assumptions " << options.assumptions.size();
    for (const int lit : options.assumptions) out << ' ' << lit;
    out << "\nvariables " << backdoor.variables.size();
    for (const int var : backdoor.variables) out << ' ' << var;
    out << '\n';
    out.close();
}

SolveResult solve_deletion_backdoor(const Cnf& input, const std::vector<SourceRow>& source,
                                    const SolveOptions& options, Stats& stats, Clock::time_point start) {
    const auto fallback = [&] {
        ++stats.backdoor_fallbacks;
        ConditionalBudget budget(options.conflict_limit);
        return finish_conditional(input, options, budget, start);
    };
    if (!supports_plain_session(input, options) || input.variables > 16'000 || source.size() > 20'000 ||
        input.literals.size() > 120'000 || options.assumptions.size() > 128) {
        return fallback();
    }
    auto fixed = scoped_values(input.variables, options.assumptions);
    if (!fixed) return fallback();
    const auto normalized = normalized_component(condition(input.variables, source, *fixed));
    const auto clauses = rows(normalized);
    const auto backdoor = find_backdoor(clauses, input.variables, stats);
    if (!backdoor) return fallback();

    const unsigned branches = 1U << backdoor->variables.size();
    if (branches * (normalized.literals.size() + std::size_t(input.variables)) > 8'000'000) return fallback();
    stats.backdoor_class = static_cast<unsigned>(backdoor->target);
    stats.backdoor_width = backdoor->variables.size();
    if (options.backend_trace) {
        *options.backend_trace << "c backdoor_scope class="
                               << (backdoor->target == ResidualClass::horn ? "horn" : "2sat") << " variables=";
        bool first = true;
        for (const int var : backdoor->variables) {
            if (!first) *options.backend_trace << ',';
            first = false;
            *options.backend_trace << var;
        }
        *options.backend_trace << '\n';
    }
    for (unsigned mask = 0; mask < branches; ++mask) {
        for (std::size_t bit = 0; bit < backdoor->variables.size(); ++bit) {
            (*fixed)[backdoor->variables[bit]] = mask & (1U << bit) ? 1 : -1;
        }
        const auto residual = condition(input.variables, clauses, *fixed);
        const auto restricted = rows(residual);
        auto result = backdoor->target == ResidualClass::horn ? horn(restricted, input.variables)
                                                             : two_sat(restricted, input.variables);
        ++stats.backdoor_leaves;
        if (result.status == 20) continue;
        if (!result.status) return fallback();
        std::vector<int> model;
        model.reserve(input.variables);
        for (int var = 1; var <= input.variables; ++var) model.push_back(result.values[var] > 0 ? var : -var);
        lift_conditioned(source, *fixed, model);
        if (options.proof) {
            std::ofstream out(options.proof, std::ios::binary);
            out.exceptions(std::ios::badbit | std::ios::failbit);
            out.close();
        }
        return {10, std::move(model), 0, 0, std::chrono::duration<double>(Clock::now() - start).count(), 0, {}};
    }
    if (options.proof) write_backdoor_proof(options, *backdoor);
    return {20, {}, 0, 0, std::chrono::duration<double>(Clock::now() - start).count(), 0, {}};
}

}  // namespace

SolveResult solve_input_cubes(const Cnf& input, const SolveOptions& options,
                              std::array<int, 2> cuts, Stats& stats) {
    const auto start = Clock::now();
    return solve_cubes(input, rows(input, options.assumptions), options, stats, start, cuts);
}

SolveResult solve(const Cnf& input, const SolveOptions& options, Mode mode, Stats& stats) {
    const auto start = Clock::now();
    const auto source = rows(input, options.assumptions);
    if (mode == Mode::symmetry) {
        return solve_symmetry(input, source, options, stats, start);
    }
    if (mode == Mode::abstraction || mode == Mode::abstraction_incremental || mode == Mode::abstraction_rebuild) {
        return solve_abstraction(input, source, options, stats, start, mode);
    }
    if (mode == Mode::cubes || mode == Mode::cubes_incremental || mode == Mode::cubes_rebuild) {
        return solve_cubes(input, source, options, stats, start, {}, mode);
    }
    if (mode == Mode::adaptive_cubes) return solve_adaptive_cubes(input, source, options, stats, start);
    if (mode == Mode::deletion_backdoor) return solve_deletion_backdoor(input, source, options, stats, start);
    const auto groups = components(source);
    if (mode == Mode::conditioned_components) {
        if (auto conditioned = repartition_conditioned(input, source, groups.size(), options, stats, start)) {
            return std::move(*conditioned);
        }
        mode = Mode::cached_normalized;
    }
    return solve_components(input, source, groups, options, mode, stats, start);
}

void log(std::ostream& out, const Stats& s) {
    out << "c component_stats parts=" << s.parts << " two_sat=" << s.two_sat << " horn=" << s.horn
        << " affine=" << s.affine << " bdd=" << s.bdd << " bdd_nodes=" << s.bdd_nodes
        << " bdd_budget_stops=" << s.bdd_budget_stops << " backend=" << s.backend
        << " certified_by_backend=" << s.certified_by_backend << " separator=" << s.separator
        << " separator_candidates=" << s.separator_candidates << " conditioned_branches=" << s.conditioned_branches
        << " cache_hits=" << s.cache_hits << " cache_misses=" << s.cache_misses << " cache_entries=" << s.cache_entries
        << " cache_payload_bytes=" << s.cache_payload_bytes
        << " conditioned_fixed=" << s.conditioned_fixed
        << " conditioned_initial_parts=" << s.conditioned_initial_parts
        << " conditioned_residual_parts=" << s.conditioned_residual_parts
        << " conditioned_work=" << s.conditioned_work
        << " conditioned_fallbacks=" << s.conditioned_fallbacks
        << " frontier=" << s.frontier << " frontier_width=" << s.frontier_width
        << " frontier_states=" << s.frontier_states << " frontier_budget_stops=" << s.frontier_budget_stops
        << " frontier_preflight_stops=" << s.frontier_preflight_stops
        << " frontier_orders=" << s.frontier_orders << " frontier_reordered=" << s.frontier_reordered
        << " frontier_numeric_width=" << s.frontier_numeric_width
        << " frontier_estimated_width=" << s.frontier_estimated_width
        << " frontier_estimated_states=" << s.frontier_estimated_states
        << " frontier_checker_estimate=" << s.frontier_checker_estimate
        << " frontier_order_us=" << s.frontier_order_us
        << " symmetry_candidates=" << s.symmetry_candidates << " symmetry_pairs=" << s.symmetry_pairs
        << " abstraction_rounds=" << s.abstraction_rounds << " abstraction_rows=" << s.abstraction_rows
        << " refinement_rows=" << s.refinement_rows << " abstraction_fallbacks=" << s.abstraction_fallbacks
        << " abstraction_sessions=" << s.abstraction_sessions
        << " abstraction_clauses_loaded=" << s.abstraction_clauses_loaded
        << " abstraction_certificate_replays=" << s.abstraction_certificate_replays
        << " cube_first=" << s.cube_first << " cube_second=" << s.cube_second << " cube_probes=" << s.cube_probes
        << " cube_leaves=" << s.cube_leaves << " cube_fallbacks=" << s.cube_fallbacks
        << " cube_sessions=" << s.cube_sessions << " cube_replay_leaves=" << s.cube_replay_leaves
        << " cube_reused_fallbacks=" << s.cube_reused_fallbacks
        << " adaptive_nodes=" << s.adaptive_nodes << " adaptive_splits=" << s.adaptive_splits
        << " adaptive_probes=" << s.adaptive_probes << " adaptive_closed=" << s.adaptive_closed
        << " adaptive_specialists=" << s.adaptive_specialists << " adaptive_packed=" << s.adaptive_packed
        << " adaptive_replay=" << s.adaptive_replay << " adaptive_work=" << s.adaptive_work
        << " adaptive_fallbacks=" << s.adaptive_fallbacks
        << " backdoor_nodes=" << s.backdoor_nodes << " backdoor_work=" << s.backdoor_work
        << " backdoor_class=" << s.backdoor_class << " backdoor_width=" << s.backdoor_width
        << " backdoor_leaves=" << s.backdoor_leaves << " backdoor_fallbacks=" << s.backdoor_fallbacks
        << '\n';
}

}  // namespace decomposition
