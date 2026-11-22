#include "backend.hpp"

#include <cadical.hpp>

#include <chrono>
#include <cstdio>
#include <memory>
#include <stdexcept>

namespace {
using Clock = std::chrono::steady_clock;
double seconds(Clock::time_point start, Clock::time_point end) {
    return std::chrono::duration<double>(end - start).count();
}
}

SolveResult solve_cnf(const Cnf& original, const char* proof_path) {
    const auto start = Clock::now();
    const auto close_file = [](std::FILE* file) { std::fclose(file); };
    const std::unique_ptr<std::FILE, decltype(close_file)> proof(
        proof_path ? std::fopen(proof_path, "wb") : nullptr, close_file);
    CaDiCaL::Solver solver;
    solver.set("quiet", 1);
    if (proof_path && (!proof || !solver.trace_proof(proof.get(), proof_path))) {
        throw std::runtime_error("could not open DRAT proof output");
    }
    solver.resize(original.variables);
    for (const int literal : original.literals) {
        solver.add(literal);
    }

    const auto loaded = Clock::now();
    const int status = solver.solve();
    if (proof) {
        solver.close_proof_trace();
        if (std::fflush(proof.get()) != 0 || std::ferror(proof.get())) {
            throw std::runtime_error("failed to write DRAT proof");
        }
    }
    const auto solved = Clock::now();

    std::vector<int> model;
    if (status == 10) {
        model.reserve(original.variables);
        for (int variable = 1; variable <= original.variables; ++variable) {
            model.push_back(solver.val(variable));
        }
    }
    return {status, std::move(model), seconds(start, loaded), seconds(loaded, solved),
            seconds(solved, Clock::now())};
}
