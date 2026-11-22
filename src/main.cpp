#include "backend.hpp"
#include "dimacs.hpp"

#include <chrono>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <string_view>

int main(int argc, char** argv) {
    constexpr auto usage = "Usage: hybrid-sat [--proof FILE] INPUT.cnf\n";
    if (argc == 2 && std::string_view(argv[1]) == "--help") {
        std::cout << usage;
        return 0;
    }
    if (argc != 2 && (argc != 4 || std::string_view(argv[1]) != "--proof")) {
        std::cerr << usage;
        return 2;
    }

    try {
        std::ios::sync_with_stdio(false);
        const auto start = std::chrono::steady_clock::now();
        std::ifstream input(argv[argc - 1]);
        if (!input) {
            throw std::runtime_error("could not open DIMACS input");
        }
        if (argc == 4 && std::filesystem::exists(argv[2]) && std::filesystem::equivalent(argv[2], argv[argc - 1])) {
            throw std::runtime_error("proof output refers to the input file");
        }
        const Cnf original = read_dimacs(input);
        const double parse_seconds =
            std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count();
        const SolveResult result = solve_cnf(original, argc == 4 ? argv[2] : nullptr);
        if (result.status == 10) {
            std::cout << "s SATISFIABLE\n";
            for (std::size_t index = 0; index < result.model.size(); ++index) {
                if (index % 16 == 0) {
                    std::cout << "v";
                }
                std::cout << ' ' << result.model[index];
                if (index % 16 == 15) {
                    std::cout << '\n';
                }
            }
            if (result.model.size() % 16 == 0) {
                std::cout << "v";
            }
            std::cout << " 0\n";
        } else {
            std::cout << (result.status == 20 ? "s UNSATISFIABLE\n" : "s UNKNOWN\n");
        }
        std::cerr << std::setprecision(10) << "c phase_seconds"
                  << " parse=" << parse_seconds << " load=" << result.load_seconds
                  << " solve_and_proof_close=" << result.solve_seconds << " model=" << result.model_seconds << '\n';
        std::cout.flush();
        if (!std::cout) {
            throw std::runtime_error("failed to write solver output");
        }
        return result.status;
    } catch (const std::exception& error) {
        std::cerr << "c error " << error.what() << '\n';
        return 2;
    }
}
