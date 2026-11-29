#include "algebra/xor.hpp"
#include "algebra/pivot.hpp"

#include <algorithm>
#include <bit>
#include <cstdlib>
#include <limits>
#include <iterator>
#include <map>
#include <numeric>
#include <set>
#include <stdexcept>
#include <tuple>
#include <unordered_map>

namespace parity {

Equation normalize(std::span<const int> literals, bool rhs) {
    std::vector<int> vars;
    for (const int literal : literals) {
        vars.push_back(std::abs(literal));
        rhs ^= literal < 0;
    }
    std::ranges::sort(vars);
    std::vector<int> canonical;
    for (const int var : vars) {
        if (!canonical.empty() && canonical.back() == var) {
            canonical.pop_back();
        } else {
            canonical.push_back(var);
        }
    }
    return {std::move(canonical), rhs, {}};
}

std::vector<Equation> native_equations(const Cnf& cnf) {
    std::vector<Equation> rows;
    for (const auto& literals : cnf.xors) {
        rows.push_back(normalize(literals));
    }
    return rows;
}

namespace {
constexpr std::size_t extract_index_limit = 100'000;

std::vector<Equation> extract_tree(const Cnf& cnf) {
    // Each sign mask is exactly the assignment falsifying that clause.
    // Bound the indexed prefix and keep every input clause in the SAT backend.
    using Masks = std::map<unsigned, std::size_t>;
    std::map<std::vector<int>, Masks> patterns;
    std::vector<Equation> equations;
    std::size_t start = 0, id = 0;
    for (std::size_t end = 0; end < cnf.literals.size() && id < extract_index_limit; ++end) {
        if (cnf.literals[end]) {
            continue;
        }
        ++id;
        const auto clause = std::span(cnf.literals).subspan(start, end - start);
        start = end + 1;
        if (clause.empty() || clause.size() > pattern_width) {
            continue;
        }
        std::vector<int> literals(clause.begin(), clause.end());
        std::ranges::sort(literals, {}, [](int lit) { return std::abs(lit); });
        std::vector<int> vars;
        unsigned mask = 0;
        for (const int lit : literals) {
            if (!vars.empty() && vars.back() == std::abs(lit)) {
                break;
            }
            mask |= unsigned(lit < 0) << vars.size();
            vars.push_back(std::abs(lit));
        }
        if (vars.size() != literals.size()) {
            continue;
        }
        if (vars.size() == 1) {
            equations.push_back({std::move(vars), mask == 0, {id}});
        } else {
            patterns[vars].try_emplace(mask, id);
        }
    }
    for (const auto& [vars, masks] : patterns) {
        if (masks.size() < (1U << (vars.size() - 1))) {
            continue;
        }
        for (unsigned forbidden = 0; forbidden < 2; ++forbidden) {
            Equation row{vars, !forbidden, {}};
            for (unsigned mask = 0; mask < (1U << vars.size()); ++mask) {
                if (unsigned(std::popcount(mask) % 2) != forbidden) {
                    continue;
                }
                const auto found = masks.find(mask);
                if (found == masks.end()) {
                    break;
                }
                row.clauses.push_back(found->second);
            }
            if (row.clauses.size() == (1U << (vars.size() - 1))) {
                equations.push_back(std::move(row));
            }
        }
    }
    return equations;
}

std::vector<Equation> extract_flat(const Cnf& cnf) {
    struct Pattern {
        std::array<int, pattern_width> vars{};
        unsigned mask = 0;
        std::uint32_t id = 0;
    };
    std::vector<Pattern> patterns;
    patterns.reserve(std::min(extract_index_limit, cnf.literals.size() / 3));
    std::vector<Equation> equations;
    std::size_t start = 0;
    std::uint32_t id = 0;
    for (std::size_t end = 0; end < cnf.literals.size() && id < extract_index_limit; ++end) {
        if (cnf.literals[end]) continue;
        ++id;
        const auto clause = std::span(cnf.literals).subspan(start, end - start);
        start = end + 1;
        if (clause.empty() || clause.size() > pattern_width) continue;
        if (clause.size() == 1) {
            equations.push_back({{std::abs(clause.front())}, clause.front() > 0, {id}});
            continue;
        }
        Pattern pattern{.id = id};
        auto literals = std::span(pattern.vars).first(clause.size());
        std::ranges::copy(clause, literals.begin());
        std::ranges::sort(literals, {}, [](int lit) { return std::abs(lit); });
        unsigned pin = 0;
        for (; pin < literals.size(); ++pin) {
            const int literal = literals[pin];
            const int var = std::abs(literal);
            if (pin && literals[pin - 1] == var) break;
            literals[pin] = var;
            pattern.mask |= unsigned(literal < 0) << pin;
        }
        if (pin == literals.size()) patterns.push_back(pattern);
    }
    std::ranges::sort(patterns, [](const Pattern& a, const Pattern& b) {
        return std::tie(a.vars, a.mask, a.id) < std::tie(b.vars, b.mask, b.id);
    });
    for (auto first = patterns.begin(); first != patterns.end();) {
        const auto& vars = first->vars;
        const auto last = std::find_if(first + 1, patterns.end(), [&](const Pattern& p) { return p.vars != vars; });
        const auto variables_end = std::find(vars.begin(), vars.end(), 0);
        const auto width = variables_end - vars.begin();
        const auto needed = 1U << (width - 1);
        if (last - first >= needed) {
            std::array<std::uint32_t, 1U << pattern_width> first_ids{};
            for (auto record = first; record != last; ++record) {
                auto& original = first_ids[record->mask];
                if (!original) original = record->id;
            }
            for (unsigned forbidden = 0; forbidden < 2; ++forbidden) {
                Equation row{{vars.begin(), variables_end}, !forbidden, {}};
                for (unsigned mask = 0; mask < 1U << width; ++mask) {
                    if (unsigned(std::popcount(mask) % 2) != forbidden) continue;
                    if (!first_ids[mask]) break;
                    row.clauses.push_back(first_ids[mask]);
                }
                if (row.clauses.size() == needed) equations.push_back(std::move(row));
            }
        }
        first = last;
    }
    return equations;
}
}  // namespace

std::vector<Equation> extract(const Cnf& cnf, ExtractIndex index) {
    return index == ExtractIndex::flat ? extract_flat(cnf) : extract_tree(cnf);
}

namespace {
class AffineOrigins {
public:
    AffineOrigins(int variables, Stats& stats, bool enabled) : pivots_(enabled ? variables + 1 : 0), stats_(stats) {}

    std::vector<std::size_t> seed(std::size_t origin) const {
        return pivots_.empty() ? std::vector<std::size_t>{} : std::vector{origin};
    }

    bool eliminate(std::vector<std::size_t>& current, int pivot) {
        if (pivots_.empty()) return true;
        const auto& row = pivots_[pivot];
        stats_.affine_provenance_work += current.size() + row.size();
        if (stats_.affine_provenance_work > 8'000'000) return false;
        scratch_.clear();
        std::ranges::set_symmetric_difference(current, row, std::back_inserter(scratch_));
        current.swap(scratch_);
        return true;
    }

    bool save(int pivot, std::vector<std::size_t> current) {
        if (pivots_.empty()) return true;
        stats_.affine_provenance_bytes += current.capacity() * sizeof(std::size_t);
        if (stats_.affine_provenance_bytes > 16 * 1024 * 1024) return false;
        pivots_[pivot] = std::move(current);
        return true;
    }

    void clear(int pivot) {
        if (!pivots_.empty()) pivots_[pivot] = std::vector<std::size_t>{};
    }

private:
    std::vector<std::vector<std::size_t>> pivots_;
    std::vector<std::size_t> scratch_;
    Stats& stats_;
};

class SparseAffineBasis {
public:
    SparseAffineBasis(int variables, bool proven, bool limit_storage)
        : pivots_(variables + 1), provenance_(variables, work_, proven), limit_storage_(limit_storage) {}

    AffineDecision load(std::span<const Equation> equations, std::size_t next_origin = 1,
                        std::vector<int>* added = nullptr) {
        for (const auto& original : equations) {
            auto origins = provenance_.seed(next_origin++);
            Equation row{original.vars, original.rhs, {}};
            while (!row.vars.empty()) {
                const int variable = row.vars.back();
                auto& pivot = pivots_[variable];
                if (pivot.vars.empty()) {
                    work_.affine_terms += row.vars.size();
                    work_.affine_storage += row.vars.capacity() * sizeof(int);
                    if (limit_storage_ && work_.affine_storage > 32 * 1024 * 1024) return {0, AffineStop::storage};
                    if (added) added->push_back(variable);
                    if (!provenance_.save(variable, std::move(origins))) return {0, AffineStop::provenance};
                    ++work_.affine_rank;
                    pivot = std::move(row);
                    row.rhs = false;
                    break;
                }
                work_.affine_work += row.vars.size() + pivot.vars.size();
                if (work_.affine_work > 32'000'000) return {0, AffineStop::work};
                if (!provenance_.eliminate(origins, variable)) return {0, AffineStop::provenance};
                merged_.clear();
                std::ranges::set_symmetric_difference(row.vars, pivot.vars, std::back_inserter(merged_));
                row.vars.swap(merged_);
                row.rhs ^= pivot.rhs;
            }
            if (row.vars.empty() && row.rhs) return {20, AffineStop::none, {}, std::move(origins)};
        }
        return {10};
    }

    std::vector<int> model() const {
        std::vector<int> values(pivots_.size() - 1);
        for (std::size_t index = 1; index < pivots_.size(); ++index) {
            const auto& row = pivots_[index];
            bool value = row.rhs;
            if (!row.vars.empty()) {
                for (const int pin : std::span(row.vars).first(row.vars.size() - 1)) value ^= values[pin - 1] > 0;
            }
            const auto var = static_cast<int>(index);
            values[index - 1] = value ? var : -var;
        }
        return values;
    }

    std::vector<Equation> release_pivots() { return std::move(pivots_); }

    void record(Stats& stats, const Stats& reused = {}) const {
        stats.affine_kernel = AffineMode::sparse;
        stats.affine_work = work_.affine_work - reused.affine_work;
        stats.affine_provenance_work = work_.affine_provenance_work - reused.affine_provenance_work;
        stats.affine_rank = work_.affine_rank;
        stats.affine_terms = work_.affine_terms;
        stats.affine_storage = work_.affine_storage;
        stats.affine_provenance_bytes = work_.affine_provenance_bytes;
    }

    AffineDecision query(std::span<const Equation> rows, std::size_t next_origin, bool reused, Stats& stats) {
        struct Rollback {
            SparseAffineBasis& basis;
            Stats committed;
            std::vector<int> added;
            ~Rollback() {
                for (const int var : added) {
                    basis.pivots_[var] = Equation{};
                    basis.provenance_.clear(var);
                }
                basis.work_ = committed;
            }
        } rollback{*this, work_, {}};
        rollback.added.reserve(rows.size());
        auto result = load(rows, next_origin, &rollback.added);
        record(stats, reused ? rollback.committed : Stats{});
        if (result.status == 10) result.model = model();
        return result;
    }

    const Stats& work() const { return work_; }

private:
    Stats work_;
    std::vector<Equation> pivots_;
    std::vector<int> merged_;
    AffineOrigins provenance_;
    bool limit_storage_;
};

AffineDecision affine_packed(int variables, std::span<const Equation> equations, Stats& stats,
                             bool proven, bool parameterization) {
    constexpr std::size_t work_limit = 16'000'000;
    constexpr std::size_t storage_limit = 32 * 1024 * 1024;
    stats.affine_kernel = AffineMode::packed;
    struct Packed {
        std::vector<std::uint64_t> bits;
        bool rhs = false;
    };
    std::vector<Packed> pivots(variables + 1);
    AffineOrigins provenance(variables, stats, proven);
    for (std::size_t index = 0; index < equations.size(); ++index) {
        const auto& original = equations[index];
        auto origins = provenance.seed(index + 1);
        Packed row;
        row.rhs = original.rhs;
        if (!original.vars.empty()) {
            row.bits.resize((original.vars.back() + 63) / 64);
            for (const int var : original.vars) row.bits[(var - 1) / 64] |= std::uint64_t{1} << ((var - 1) % 64);
        }
        while (!row.bits.empty()) {
            const auto variable = 64 * (row.bits.size() - 1) + std::bit_width(row.bits.back());
            auto& pivot = pivots[variable];
            if (pivot.bits.empty()) {
                for (const auto word : row.bits) stats.affine_terms += std::popcount(word);
                stats.affine_storage += row.bits.capacity() * sizeof(std::uint64_t);
                if (stats.affine_storage > storage_limit) return {0, AffineStop::storage};
                if (!provenance.save(variable, std::move(origins))) return {0, AffineStop::provenance};
                ++stats.affine_rank;
                pivot = std::move(row);
                row.rhs = false;
                break;
            }
            stats.affine_work += row.bits.size();
            if (stats.affine_work > work_limit) return {0, AffineStop::work};
            if (!provenance.eliminate(origins, variable)) return {0, AffineStop::provenance};
            for (std::size_t i = 0; i < row.bits.size(); ++i) row.bits[i] ^= pivot.bits[i];
            row.rhs ^= pivot.rhs;
            while (!row.bits.empty() && !row.bits.back()) row.bits.pop_back();
        }
        if (row.bits.empty() && row.rhs) return {20, AffineStop::none, {}, std::move(origins)};
    }
    std::vector<std::uint64_t> values((variables + 63) / 64);
    std::vector<int> model(variables);
    for (int i = 0; i < variables; ++i) {
        const auto& row = pivots[i + 1];
        bool value = row.rhs;
        for (std::size_t w = 0; w < row.bits.size(); ++w) value ^= std::popcount(row.bits[w] & values[w]) % 2;
        if (value) values[i / 64] |= std::uint64_t{1} << (i % 64);
        model[i] = value ? i + 1 : -i - 1;
    }
    std::vector<Equation> basis;
    if (parameterization) {
        basis.resize(variables + 1);
        for (int var = 1; var <= variables; ++var) {
            const auto& row = pivots[var];
            basis[var].rhs = row.rhs;
            for (std::size_t word = 0; word < row.bits.size(); ++word) {
                for (auto bits = row.bits[word]; bits; bits &= bits - 1) {
                    basis[var].vars.push_back(static_cast<int>(64 * word + std::countr_zero(bits) + 1));
                }
            }
        }
    }
    return {10, AffineStop::none, std::move(model), {}, std::move(basis)};
}
}  // namespace

struct AffineSession::State {
    State(int variables, std::span<const Equation> base, bool provenance)
        : basis(variables, provenance, true), base_rows(base.size()), result(basis.load(base)) {}
    SparseAffineBasis basis;
    std::size_t base_rows;
    AffineDecision result;
};

AffineSession::AffineSession(int variables, std::span<const Equation> base, bool provenance)
    : state_(std::make_unique<State>(variables, base, provenance)) {}
AffineSession::~AffineSession() = default;

AffineDecision AffineSession::query(std::span<const Equation> scope, bool reused, Stats& stats) {
    auto& state = *state_;
    (reused ? stats.affine_base_rows_reused : stats.affine_base_rows_loaded) = state.base_rows;
    if (state.result.status != 10) {
        state.basis.record(stats, reused ? state.basis.work() : Stats{});
        return state.result;
    }
    return state.basis.query(scope, state.base_rows + 1, reused, stats);
}

AffineDecision affine_decide(int variables, std::span<const Equation> equations, AffineMode mode, Stats& stats,
                             bool provenance, bool parameterization) {
    const bool adaptive = mode == AffineMode::adaptive;
    if (adaptive) {
        std::size_t sparse_terms = 0, packed_words = 0;
        for (const auto& row : equations) {
            if (row.vars.empty()) continue;
            sparse_terms += row.vars.size();
            packed_words += (row.vars.back() + 63) / 64;
        }
        mode = sparse_terms > 2 * packed_words ? AffineMode::packed : AffineMode::sparse;
    }
    if (mode == AffineMode::packed) return affine_packed(variables, equations, stats, provenance, parameterization);
    if (mode != AffineMode::sparse) return {0, AffineStop::unsupported};
    SparseAffineBasis basis(variables, provenance, adaptive || provenance || parameterization);
    auto result = basis.load(equations);
    basis.record(stats);
    if (result.status != 10) return result;
    result.model = basis.model();
    if (parameterization) result.pivots = basis.release_pivots();
    return result;
}

bool affine_covers(const Cnf& cnf, std::span<const Equation> equations, Stats& stats) {
    const auto clauses = std::ranges::count(cnf.literals, 0);
    std::vector<bool> covered(clauses + 1);
    for (const auto& eq : equations) {
        stats.affine_units += eq.vars.size() == 1;
        stats.affine_rows += eq.vars.size() > 1;
        for (const auto index : eq.clauses) {
            if (!covered[index]) {
                ++stats.affine_covered;
                covered[index] = true;
            }
        }
    }
    return stats.affine_covered == static_cast<std::size_t>(clauses);
}

std::optional<std::vector<int>> affine_model(const Cnf& cnf, std::span<const Equation> equations,
                                             AffineMode mode, Stats& stats) {
    if (!affine_covers(cnf, equations, stats)) return std::nullopt;
    auto result = affine_decide(cnf.variables, equations, mode, stats, false);
    return result.status == 10 ? std::optional(std::move(result.model)) : std::nullopt;
}

namespace {
void encode_small(std::span<const int> vars, bool rhs, std::vector<int>& clauses) {
    for (unsigned mask = 0; mask < (1U << vars.size()); ++mask) {
        if (bool(std::popcount(mask) % 2) == rhs) {
            continue;
        }
        for (std::size_t col = 0; col < vars.size(); ++col) {
            clauses.push_back((mask & (1U << col)) ? -vars[col] : vars[col]);
        }
        clauses.push_back(0);
    }
}
}

void encode(const std::vector<Equation>& native, int& variables, std::vector<int>& clauses) {
    for (const auto& row : native) {
        if (row.vars.size() < 3) {
            encode_small(row.vars, row.rhs, clauses);
            continue;
        }
        int accumulator = row.vars.front();
        for (std::size_t index = 1; index + 1 < row.vars.size(); ++index) {
            if (variables == std::numeric_limits<int>::max() - 1) {
                throw std::runtime_error("too many XOR encoding variables");
            }
            const std::array gate{accumulator, row.vars[index], ++variables};
            encode_small(gate, false, clauses);
            accumulator = variables;
        }
        const std::array tail{accumulator, row.vars.back()};
        encode_small(tail, row.rhs, clauses);
    }
}

bool bit(const Bits& bits, std::size_t index) {
    return (bits[index / 64] >> (index % 64)) & 1U;
}

void toggle(Bits& bits, std::size_t index) {
    bits[index / 64] ^= std::uint64_t{1} << (index % 64);
}

std::size_t weight(const Bits& bits) {
    std::size_t result = 0;
    for (auto word : bits) {
        result += std::popcount(word);
    }
    return result;
}

namespace {
Matrix matrix_for(const std::vector<Equation>& equations, std::vector<int> vars,
                  std::vector<std::size_t> ids) {
    Matrix matrix{std::move(vars), std::move(ids), {}};
    matrix.rows.reserve(matrix.origins.size());
    for (std::size_t local = 0; local < matrix.origins.size(); ++local) {
        const auto& equation = equations[matrix.origins[local]];
        Row row{{}, {}, equation.rhs};
        toggle(row.origins, local);
        for (const int var : equation.vars) {
            toggle(row.variables, std::ranges::lower_bound(matrix.vars, var) - matrix.vars.begin());
        }
        matrix.rows.push_back(row);
    }
    return matrix;
}

void split_group(const std::vector<Equation>& equations, std::span<const std::size_t> ids,
                 std::vector<Matrix>& blocks, Stats& stats) {
    constexpr std::size_t block_limit = 128;
    constexpr std::size_t overlap = 16;
    ++stats.split_groups;
    std::vector<std::size_t> block;
    std::set<int> variables;
    const auto fits = [&](const Equation& row) {
        const auto extra = std::ranges::count_if(row.vars, [&](int var) { return !variables.contains(var); });
        return block.size() < matrix_limit && variables.size() + extra <= matrix_limit;
    };
    const auto save = [&] {
        blocks.push_back(matrix_for(equations, {variables.begin(), variables.end()}, block));
        ++stats.split_blocks;
    };
    for (const auto id : ids) {
        const auto& row = equations[id];
        if (row.vars.size() > matrix_limit || blocks.size() == block_limit) {
            ++stats.split_skipped_rows;
            continue;
        }
        if (!fits(row)) {
            save();
            if (blocks.size() == block_limit) {
                block.clear();
                ++stats.split_skipped_rows;
                continue;
            }
            block.erase(block.begin(), block.end() - std::min(overlap, block.size()));
            variables.clear();
            for (const auto previous : block) {
                const auto& support = equations[previous].vars;
                variables.insert(support.begin(), support.end());
            }
            if (!fits(row)) {
                block.clear();
                variables.clear();
            }
        }
        block.push_back(id);
        variables.insert(row.vars.begin(), row.vars.end());
    }
    if (!block.empty()) {
        save();
    }
}
}  // namespace

std::vector<std::size_t> degree_two_conflict(std::span<const Equation> equations) {
    if (equations.size() < 2 || equations.size() > 100'000) {
        return {};
    }
    std::vector<std::size_t> parent(equations.size());
    std::iota(parent.begin(), parent.end(), 0);
    const auto root = [&parent](std::size_t id) {
        while (id != parent[id]) {
            id = parent[id] = parent[parent[id]];
        }
        return id;
    };
    struct Occurrence {
        std::size_t first;
        unsigned degree;
    };
    std::unordered_map<int, Occurrence> variables;
    std::size_t cells = 0;
    for (std::size_t i = 0; i < equations.size(); ++i) {
        cells += equations[i].vars.size();
        if (cells > 500'000) {
            return {};
        }
        for (const int variable : equations[i].vars) {
            const auto [it, fresh] = variables.try_emplace(variable, Occurrence{i, 1});
            if (!fresh) {
                ++it->second.degree;
                parent[root(i)] = root(it->second.first);
            }
        }
    }
    struct Component {
        std::size_t count = 0;
        bool odd = false;
        bool invalid = false;
    };
    std::vector<Component> components(equations.size());
    for (std::size_t i = 0; i < equations.size(); ++i) {
        auto& component = components[root(i)];
        ++component.count;
        component.odd ^= equations[i].rhs;
        component.invalid |= equations[i].vars.empty();
    }
    for (const auto& [_, occurrence] : variables) {
        if (occurrence.degree != 2) {
            components[root(occurrence.first)].invalid = true;
        }
    }
    auto smallest = equations.size();
    for (std::size_t i = 0; i < components.size(); ++i) {
        const auto& component = components[i];
        if (component.odd && !component.invalid &&
            (smallest == equations.size() || component.count < components[smallest].count)) {
            smallest = i;
        }
    }
    std::vector<std::size_t> conflict;
    if (smallest != equations.size()) {
        conflict.reserve(components[smallest].count);
        for (std::size_t i = 0; i < equations.size(); ++i) {
            if (root(i) == smallest) conflict.push_back(i);
        }
    }
    return conflict;
}

std::vector<Matrix> partition(const std::vector<Equation>& equations, Stats& stats,
                              std::vector<Matrix>* bounded_root) {
    std::vector<std::size_t> parent(equations.size());
    std::iota(parent.begin(), parent.end(), 0);
    const auto root = [&parent](std::size_t id) {
        while (id != parent[id]) {
            id = parent[id] = parent[parent[id]];
        }
        return id;
    };
    std::unordered_map<int, std::size_t> first;
    for (std::size_t id = 0; id < equations.size(); ++id) {
        for (const int var : equations[id].vars) {
            const auto [entry, inserted] = first.try_emplace(var, id);
            if (!inserted) {
                parent[root(id)] = root(entry->second);
            }
        }
    }
    std::map<std::size_t, std::vector<std::size_t>> groups;
    for (std::size_t id = 0; id < equations.size(); ++id) {
        groups[root(id)].push_back(id);
    }
    std::vector<Matrix> matrices;
    const auto oversized = [&](std::span<const std::size_t> ids) {
        ++stats.omitted;
        if (bounded_root) {
            split_group(equations, ids, *bounded_root, stats);
        }
    };
    for (auto& [_, ids] : groups) {
        if (ids.size() > matrix_limit) {
            oversized(ids);
            continue;
        }
        std::vector<int> vars;
        for (const auto id : ids) {
            const auto& row = equations[id];
            vars.insert(vars.end(), row.vars.begin(), row.vars.end());
        }
        std::ranges::sort(vars);
        const auto duplicate = std::ranges::unique(vars);
        vars.erase(duplicate.begin(), duplicate.end());
        if (vars.size() > matrix_limit) {
            oversized(ids);
            continue;
        }
        matrices.push_back(matrix_for(equations, std::move(vars), std::move(ids)));
    }
    stats.components = matrices.size();
    return matrices;
}

void substitute(std::vector<Row>& rows, std::span<const Row> original,
                std::size_t col, bool value) {
    for (std::size_t index = 0; index < rows.size(); ++index) {
        if (bit(original[index].variables, col)) {
            toggle(rows[index].variables, col);
            rows[index].rhs ^= value;
        }
    }
}

namespace {
constexpr std::size_t no_column = matrix_limit;

std::size_t leading_column(const Bits& support) {
    for (std::size_t i = 0; i < support.size(); ++i) {
        if (support[i]) {
            return i * 64 + std::countr_zero(support[i]);
        }
    }
    return no_column;
}

void add_row(Row& target, const Row& base) {
    for (std::size_t i = 0; i < target.variables.size(); ++i) {
        target.variables[i] ^= base.variables[i];
        target.origins[i] ^= base.origins[i];
    }
    target.rhs ^= base.rhs;
}

void visit_bits(const Bits& mask, const auto& visit) {
    for (std::size_t i = 0; i < mask.size(); ++i) {
        for (auto word = mask[i]; word; word &= word - 1) {
            visit(i * 64 + std::countr_zero(word));
        }
    }
}

void visit_affected(const std::vector<Row>& rows, const std::vector<Bits>& incidence, std::size_t column,
                    const auto& visit) {
    if (incidence.empty()) {
        for (std::size_t row = 0; row < rows.size(); ++row) {
            if (bit(rows[row].variables, column)) {
                visit(row);
            }
        }
    } else {
        visit_bits(incidence[column], visit);
    }
}

void visit_undo_mask(std::size_t rows, bool indexed, const Bits& mask, const auto& visit) {
    if (indexed) {
        visit_bits(mask, visit);
    } else {
        for (std::size_t row = 0; row < rows; ++row) {
            if (bit(mask, row)) {
                visit(row);
            }
        }
    }
}
}  // namespace

Reduction reduce(std::span<const Row> input, std::size_t columns) {
    Reduction result{{input.begin(), input.end()}, 0, false};
    auto& rows = result.rows;
    for (std::size_t col = 0; col < columns && result.rank < rows.size(); ++col) {
        const auto pivot = std::find_if(rows.begin() + result.rank, rows.end(),
                                       [col](const Row& row) { return bit(row.variables, col); });
        if (pivot == rows.end()) {
            continue;
        }
        std::iter_swap(rows.begin() + result.rank, pivot);
        const auto& base = rows[result.rank];
        for (auto& row : rows) {
            if (&row == &base || !bit(row.variables, col)) {
                continue;
            }
            add_row(row, base);
        }
        ++result.rank;
    }
    for (std::size_t index = result.rank; index < rows.size(); ++index) {
        result.inconsistent |= rows[index].rhs;
    }
    return result;
}

PivotProjection::PivotProjection(std::span<const Row> equations, std::size_t columns, PivotLookup lookup)
    : lookup_(lookup) {
    if (equations.size() > matrix_limit || columns > matrix_limit) {
        throw std::invalid_argument("pivot projection exceeds the packed matrix size");
    }
    pivots_.assign(columns, absent);
    auto reduced = reduce(equations, columns);
    rows_ = std::move(reduced.rows);
    for (std::size_t i = 0; i < reduced.rank; ++i) {
        pivots_[leading_column(rows_[i].variables)] = i;
    }
    for (std::size_t i = reduced.rank; i < rows_.size(); ++i) {
        inconsistent_ += rows_[i].rhs;
    }
    history_.reserve(columns);
    if (lookup_ == PivotLookup::indexed) {
        rebuild_index();
    } else if (lookup_ == PivotLookup::adaptive) {
        select_index();
    }
}

void PivotProjection::rebuild_index() {
    incidence_.assign(pivots_.size(), Bits{});
    for (std::size_t row = 0; row < rows_.size(); ++row) {
        visit_bits(rows_[row].variables, [&](std::size_t column) { toggle(incidence_[column], row); });
    }
}

void PivotProjection::select_index() {
    const auto active = pivots_.size() - history_.size();
    if (rows_.size() < 24 || active < 16) {
        incidence_.clear();
        return;
    }
    std::size_t nonzero = 0;
    for (const auto& row : rows_) {
        nonzero += weight(row.variables);
    }
    const auto area = active * rows_.size();
    if (indexed() && nonzero * 6 > area) {
        incidence_.clear();
    } else if (!indexed() && active >= 24 && nonzero * 12 <= area) {
        rebuild_index();
    }
}

void PivotProjection::reconsider_index() {
    if (lookup_ == PivotLookup::adaptive && ++updates_ % 64 == 0) {
        select_index();
    }
}

void PivotProjection::transpose_delta(const Bits& columns, const Bits& changed_rows) {
    if (indexed()) {
        visit_bits(columns, [&](std::size_t col) {
            for (std::size_t word = 0; word < changed_rows.size(); ++word) {
                incidence_[col][word] ^= changed_rows[word];
            }
        });
    }
}

void PivotProjection::assign(std::size_t column, bool value) {
    Update record{column, pivots_[column], absent, value};
    if (record.pivot == absent) {
        // Removing a free column preserves the existing pivot columns.
        visit_affected(rows_, incidence_, column, [&](std::size_t i) {
            auto& row = rows_[i];
            toggle(row.variables, column);
            row.rhs ^= value;
            toggle(record.changed_rows, i);
        });
    } else {
        // Only its pivot row has a set bit in this column.
        auto& base = rows_[record.pivot];
        toggle(base.variables, column);
        base.rhs ^= value;
        pivots_[column] = absent;
        record.replacement = leading_column(base.variables);
        if (record.replacement == absent) {
            inconsistent_ += base.rhs;
        } else {
            pivots_[record.replacement] = record.pivot;
            visit_affected(rows_, incidence_, record.replacement, [&](std::size_t i) {
                if (i != record.pivot) {
                    add_row(rows_[i], base);
                    toggle(record.changed_rows, i);
                }
            });
            transpose_delta(base.variables, record.changed_rows);
        }
    }
    if (indexed()) {
        incidence_[column] = {};
    }
    history_.push_back(record);
    reconsider_index();
}

void PivotProjection::undo(std::size_t column) {
    if (history_.empty() || history_.back().column != column) {
        throw std::logic_error("pivot projection requires stack-ordered undo");
    }
    const auto record = history_.back();
    history_.pop_back();
    if (record.pivot == absent) {
        visit_undo_mask(rows_.size(), indexed(), record.changed_rows, [&](std::size_t i) {
            toggle(rows_[i].variables, column);
            rows_[i].rhs ^= record.value;
        });
        if (indexed()) {
            incidence_[column] = record.changed_rows;
        }
        reconsider_index();
        return;
    }
    auto& base = rows_[record.pivot];
    if (record.replacement == absent) {
        inconsistent_ -= base.rhs;
    } else {
        visit_undo_mask(rows_.size(), indexed(), record.changed_rows, [&](std::size_t i) {
            add_row(rows_[i], base);
        });
        transpose_delta(base.variables, record.changed_rows);
        pivots_[record.replacement] = absent;
    }
    toggle(base.variables, column);
    base.rhs ^= record.value;
    pivots_[column] = record.pivot;
    if (indexed()) {
        toggle(incidence_[column], record.pivot);
    }
    reconsider_index();
}

const Row* PivotProjection::conflict() const {
    if (!inconsistent_) {
        return nullptr;
    }
    const auto row = std::ranges::find_if(rows_, [](const Row& row) {
        return row.rhs && leading_column(row.variables) == absent;
    });
    if (row == rows_.end()) {
        throw std::logic_error("pivot conflict count and rows disagree");
    }
    return &*row;
}

const Row* PivotProjection::unit() const {
    for (const auto pivot : pivots_) {
        if (pivot != absent && weight(rows_[pivot].variables) == 1) {
            return &rows_[pivot];
        }
    }
    return nullptr;
}


namespace {
std::vector<std::size_t> sources(const Matrix& matrix, const Row& row) {
    std::vector<std::size_t> ids;
    for (std::size_t index = 0; index < matrix.origins.size(); ++index) {
        if (bit(row.origins, index)) {
            ids.push_back(matrix.origins[index]);
        }
    }
    return ids;
}
}

Lemma explain(const Matrix& matrix, const Row& row, std::span<const std::int8_t> values) {
    Bits support{};
    for (std::size_t index = 0; index < matrix.rows.size(); ++index) {
        if (!bit(row.origins, index)) {
            continue;
        }
        for (std::size_t word = 0; word < support.size(); ++word) {
            support[word] ^= matrix.rows[index].variables[word];
        }
    }
    Lemma lemma{{}, sources(matrix, row)};
    for (std::size_t col = 0; col < matrix.vars.size(); ++col) {
        if (!bit(support, col)) {
            continue;
        }
        const int var = matrix.vars[col];
        const int value = values[col];
        lemma.clause.push_back((value == 1 || (value == 0 && !row.rhs)) ? -var : var);
    }
    return lemma;
}

std::vector<Lemma> root_lemmas(const Matrix& matrix, Stats& stats, bool binary) {
    const auto reduced = reduce(matrix.rows, matrix.vars.size());
    stats.rank += reduced.rank;
    const auto nonzeros = [](const auto& rows) {
        std::size_t count = 0;
        for (const auto& row : rows) {
            count += weight(row.variables);
        }
        return count;
    };
    const auto before = nonzeros(matrix.rows);
    const auto after = nonzeros(reduced.rows);
    stats.fill_in += after > before ? after - before : 0;
    std::vector<Lemma> result;
    const std::vector<std::int8_t> unassigned(matrix.vars.size());
    const auto emit_binary = [&](const Row& row) {
        std::array<int, 2> variables{};
        std::size_t count = 0;
        for (std::size_t col = 0; col < matrix.vars.size(); ++col) {
            if (bit(row.variables, col)) {
                variables[count++] = matrix.vars[col];
            }
        }
        const int right = row.rhs ? variables[1] : -variables[1];
        result.push_back({{variables[0], right}, sources(matrix, row)});
        result.push_back({{-variables[0], -right}, sources(matrix, row)});
    };
    std::map<Bits, std::size_t> expressions;
    for (std::size_t index = 0; index < reduced.rows.size(); ++index) {
        const auto& row = reduced.rows[index];
        const auto width = weight(row.variables);
        if (!width && row.rhs) {
            return {{{}, sources(matrix, row)}};
        }
        if (width == 1 && matrix.vars.size() > 1) {
            result.push_back(explain(matrix, row, unassigned));
        }
        if (!binary || width < 2) {
            continue;
        }
        if (width == 2 && matrix.vars.size() > 2) {
            emit_binary(row);
        }
        // RREF expressions with identical free-variable support differ only by a constant.
        Bits free = row.variables;
        std::size_t pivot = 0;
        while (!bit(free, pivot)) {
            ++pivot;
        }
        toggle(free, pivot);
        const auto [entry, inserted] = expressions.try_emplace(free, index);
        if (!inserted && width > 2) {
            const auto& other = reduced.rows[entry->second];
            Row pair{{}, {}, row.rhs != other.rhs};
            for (std::size_t word = 0; word < free.size(); ++word) {
                pair.variables[word] = row.variables[word] ^ other.variables[word];
                pair.origins[word] = row.origins[word] ^ other.origins[word];
            }
            emit_binary(pair);
        }
    }
    return result;
}
}  // namespace parity
