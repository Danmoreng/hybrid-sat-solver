#pragma once

#include "circuit/circuit.hpp"

#include <filesystem>
#include <string_view>

namespace circuit {

struct AigerTiming {
    double read = 0;
    double rewrite = 0;
};

struct Command {
    bool enabled = false;
    bool compile_only = false;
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
    Graph prepare(std::istream& left, std::span<const int> assumptions, Stats& stats, AigerTiming& timing) const;
    void emit(const Graph& graph, const Cnf& formula) const;
};

void log_stats(std::ostream& out, const Stats& stats, const Cnf& formula);

}  // namespace circuit
