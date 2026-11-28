#pragma once

#include "circuit/circuit.hpp"

#include <filesystem>
#include <string_view>

namespace circuit {

struct PreparationStats {
    bool timing = false;
    bool packed_solve = false;
    bool early_aig_crossover = false;
    bool skip_auto_aig_cuts = false;
    bool early_aig_codegen = false;
    bool measured = false;
    double read_seconds = 0;
    double query_seconds = 0;
    double optimize_seconds = 0;
    Mode selected = Mode::off;
    std::string_view reason{};
    std::size_t free_inputs = 0;
    std::size_t live_gates = 0;
};

struct Command {
    bool enabled = false;
    bool compile_only = false;
    bool auto_mode = false;
    Mode mode = Mode::off;
    std::filesystem::path miter;
    std::filesystem::path view;
    std::filesystem::path cnf;
    std::filesystem::path aig;
    std::filesystem::path anf_trace;
    std::filesystem::path pb_trace;
    std::filesystem::path xnf_trace;
    std::filesystem::path arithmetic_proof;
    std::vector<std::pair<std::size_t, bool>> expected;

    bool parse(std::string_view arg, int& index, int argc, char** argv);
    void validate(const char* input, const char* proof) const;
    Graph prepare(std::istream& left, std::span<const int> assumptions, Stats& stats,
                  PreparationStats& preparation) const;
    void emit(const Graph& graph, const Cnf& formula) const;
};

void log_stats(std::ostream& out, const Stats& stats, CnfDimensions dimensions);

}  // namespace circuit
