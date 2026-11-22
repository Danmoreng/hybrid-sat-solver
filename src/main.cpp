#include "backend.hpp"
#include "dimacs.hpp"

#include <openssl/sha.h>

#include <array>
#include <charconv>
#include <chrono>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <iterator>
#include <sstream>
#include <stdexcept>
#include <string_view>

namespace {
constexpr auto usage =
    "Usage: hybrid-sat [--xor=off|extract|root|rebuild|trail] [--native-xor] "
    "[--assume LIT] [--proof FILE] [--proof-format=drat|xor] INPUT\n";

parity::Mode parse_mode(std::string_view mode) {
    constexpr std::array names{"off", "extract", "root", "rebuild", "trail"};
    for (std::size_t index = 0; index < names.size(); ++index) {
        if (mode == names[index]) {
            return static_cast<parity::Mode>(index);
        }
    }
    throw std::runtime_error("unknown XOR mode");
}

int parse_literal(std::string_view text) {
    int literal;
    const auto [end, error] = std::from_chars(text.data(), text.data() + text.size(), literal);
    if (error != std::errc{} || end != text.data() + text.size() || !literal) {
        throw std::runtime_error("invalid assumption literal");
    }
    return literal;
}

std::string hash(std::string_view input) {
    std::array<unsigned char, SHA256_DIGEST_LENGTH> digest;
    if (!SHA256(reinterpret_cast<const unsigned char*>(input.data()), input.size(), digest.data())) {
        throw std::runtime_error("could not hash certificate input");
    }
    constexpr std::string_view hex = "0123456789abcdef";
    std::string result;
    for (const unsigned char byte : digest) {
        result += hex[byte >> 4];
        result += hex[byte & 0xf];
    }
    return result;
}
}  // namespace

int main(int argc, char** argv) {
    if (argc == 2 && std::string_view(argv[1]) == "--help") {
        std::cout << usage;
        return 0;
    }
    if (argc < 2) {
        std::cerr << usage;
        return 2;
    }
    try {
        SolveOptions options;
        std::string_view proof_format;
        for (int index = 1; index + 1 < argc; ++index) {
            const std::string_view token(argv[index]);
            if (token.starts_with("--xor=")) {
                options.mode = parse_mode(token.substr(6));
            } else if (token == "--native-xor") {
                options.native = true;
            } else if (token.starts_with("--proof-format=")) {
                proof_format = token.substr(15);
                if (proof_format != "drat" && proof_format != "xor") {
                    throw std::runtime_error("unknown proof format");
                }
            } else if (token == "--proof" && index + 2 < argc) {
                if (options.proof) {
                    throw std::runtime_error("proof output specified twice");
                }
                options.proof = argv[++index];
            } else if (token == "--assume" && index + 2 < argc) {
                options.assumptions.push_back(parse_literal(argv[++index]));
            } else {
                throw std::runtime_error(std::string("invalid option: ") + argv[index]);
            }
        }
        const bool needs_hybrid_proof = options.mode != parity::Mode::off ||
                                        options.native || !options.assumptions.empty();
        if (options.proof && needs_hybrid_proof && proof_format == "drat") {
            throw std::runtime_error("this query requires the hybrid XOR certificate format");
        }
        options.hybrid_proof = needs_hybrid_proof || proof_format == "xor";

        std::ios::sync_with_stdio(false);
        const auto start = std::chrono::steady_clock::now();
        std::ifstream input(argv[argc - 1], std::ios::binary);
        if (!input) {
            throw std::runtime_error("could not open DIMACS input");
        }
        if (options.proof && std::filesystem::exists(options.proof) &&
            std::filesystem::equivalent(options.proof, argv[argc - 1])) {
            throw std::runtime_error("proof output refers to the input file");
        }
        std::string digest;
        Cnf original;
        if (options.proof && options.hybrid_proof) {
            std::string contents((std::istreambuf_iterator<char>(input)), std::istreambuf_iterator<char>());
            digest = hash(contents);
            options.digest = digest;
            std::istringstream snapshot(std::move(contents));
            original = read_dimacs(snapshot, options.native);
        } else {
            original = read_dimacs(input, options.native);
        }
        for (const int literal : options.assumptions) {
            if (literal < -original.variables || literal > original.variables) {
                throw std::runtime_error("assumption outside original variables");
            }
        }
        const double parse_seconds =
            std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count();
        const SolveResult result = solve_cnf(original, options);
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
                  << " parse=" << parse_seconds << " algebra=" << result.algebra_seconds << " load=" << result.load_seconds
                  << " solve_and_proof_close=" << result.solve_seconds << " model=" << result.model_seconds << '\n';
        if (options.mode != parity::Mode::off) {
            const auto& stats = result.xor_stats;
            std::cerr << "c xor_stats recovered=" << stats.recovered << " components=" << stats.components
                      << " omitted=" << stats.omitted << " rank=" << stats.rank << " fill_in=" << stats.fill_in
                      << " root_skipped=" << stats.root_skipped << " root_clauses=" << stats.root_clauses << " propagations=" << stats.propagations
                      << " reasons=" << stats.reasons << " conflicts=" << stats.conflicts
                      << " backtracks=" << stats.backtracks << " rebuilds=" << stats.rebuilds
                      << " disabled=" << stats.disabled << '\n';
        }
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
