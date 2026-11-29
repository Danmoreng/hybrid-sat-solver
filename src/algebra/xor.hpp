#pragma once

#include "dimacs.hpp"

#include <array>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <memory>
#include <optional>
#include <span>
#include <vector>

namespace parity {

enum class Mode { off, extract, root, rebuild, trail, pivot, pivot_sparse, pivot_auto };
enum class Observation { all, active, gated };
enum class AffineMode { off, sparse, packed, adaptive };
enum class ExtractIndex { tree, flat };
inline bool uses_trail(Mode mode) { return mode >= Mode::rebuild; }
constexpr std::size_t matrix_limit = 256;
constexpr std::size_t pattern_width = 8;
using Bits = std::array<std::uint64_t, matrix_limit / 64>;

struct Equation {
    std::vector<int> vars;
    bool rhs;
    // Source clause IDs in one-based original CNF order. Native rows have no IDs here.
    std::vector<std::size_t> clauses;
};

enum class AffineStop { none, unsupported, uncovered, work, storage, provenance, certificate };
struct AffineDecision {
    int status = 0;
    AffineStop stop = AffineStop::none;
    std::vector<int> model{};
    std::vector<std::size_t> origins{};
    // Indexed by pivot variable. An empty support denotes a free coordinate.
    std::vector<Equation> pivots{};
};

struct Lemma {
    std::vector<int> clause;
    std::vector<std::size_t> origins;
};

struct Row {
    Bits variables{};
    Bits origins{};
    bool rhs = false;
};

struct Matrix {
    std::vector<int> vars;
    std::vector<std::size_t> origins;
    std::vector<Row> rows;
};

struct Reduction {
    std::vector<Row> rows;
    std::size_t rank;
    bool inconsistent;
};

struct Stats {
    std::size_t extract_us = 0;
    std::size_t recovered = 0, components = 0, omitted = 0, rank = 0, fill_in = 0;
    std::size_t root_skipped = 0, root_clauses = 0, propagations = 0, reasons = 0, conflicts = 0;
    std::size_t backtracks = 0, rebuilds = 0, disabled = 0;
    std::size_t active_initial = 0, inactive_initial = 0, gated_initial = 0, observed_variables = 0;
    std::size_t pivot_bases = 0, pivot_assigns = 0, pivot_undos = 0, pivot_scans = 0;
    std::size_t pivot_index_builds = 0, pivot_index_drops = 0, pivot_index_updates = 0;
    std::size_t split_groups = 0, split_blocks = 0, split_skipped_rows = 0;
    std::size_t decision_suggestions = 0, decision_row_scans = 0;
    std::size_t graph_examined = 0, graph_conflict_rows = 0;
    std::size_t affine_covered = 0, affine_units = 0, affine_rows = 0, affine_rank = 0;
    std::size_t affine_work = 0, affine_terms = 0, affine_storage = 0;
    std::size_t affine_provenance_work = 0, affine_provenance_bytes = 0, affine_nullity = 0;
    int affine_status = 0;
    AffineStop affine_stop = AffineStop::none;
    AffineMode affine_kernel = AffineMode::off;
    std::size_t affine_base_rows_loaded = 0, affine_base_rows_reused = 0;
};

// The base rows keep their original ordinal order. Scopes add only temporary rows.
class AffineSession {
public:
    AffineSession(int variables, std::span<const Equation> base, bool provenance);
    ~AffineSession();
    AffineDecision query(std::span<const Equation> scope, bool reused, Stats& stats);
private:
    struct State;
    std::unique_ptr<State> state_;
};

Equation normalize(std::span<const int> literals, bool rhs = true);
std::vector<Equation> native_equations(const Cnf& cnf);
std::vector<Equation> extract(const Cnf& cnf, ExtractIndex index = ExtractIndex::flat);
AffineDecision affine_decide(int variables, std::span<const Equation> equations,
                             AffineMode mode, Stats& stats, bool provenance,
                             bool parameterization = false);
bool affine_covers(const Cnf& cnf, std::span<const Equation> equations, Stats& stats);
std::optional<std::vector<int>> affine_model(const Cnf& cnf, std::span<const Equation> equations,
                                             AffineMode mode, Stats& stats);
void encode(const std::vector<Equation>& native, int& variables, std::vector<int>& clauses);
std::vector<Matrix> partition(const std::vector<Equation>& equations, Stats& stats,
                              std::vector<Matrix>* bounded_root = nullptr);
std::vector<std::size_t> degree_two_conflict(std::span<const Equation> equations);

bool bit(const Bits& bits, std::size_t index);
void toggle(Bits& bits, std::size_t index);
std::size_t weight(const Bits& bits);
void substitute(std::vector<Row>& rows, std::span<const Row> original,
                std::size_t col, bool value);
Reduction reduce(std::span<const Row> input, std::size_t columns);
std::vector<Lemma> root_lemmas(const Matrix& matrix, Stats& stats, bool binary = true);
Lemma explain(const Matrix& matrix, const Row& row, std::span<const std::int8_t> values);

}  // namespace parity
