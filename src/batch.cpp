#include "batch.hpp"
#include "backend.hpp"

#include <filesystem>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

namespace {
class StreamOutput {
public:
    StreamOutput(std::ostream& stream, const std::filesystem::path& path)
        : stream_(stream), file_(path, std::ios::binary) {
        if (!file_) {
            throw std::runtime_error("could not open batch job output");
        }
        previous_ = stream_.rdbuf(file_.rdbuf());
    }

    ~StreamOutput() { stream_.rdbuf(previous_); }

    void finish() {
        stream_.flush();
        if (!stream_) {
            throw std::runtime_error("failed to write batch job output");
        }
        file_.close();
        if (!file_) {
            throw std::runtime_error("failed to close batch job output");
        }
    }

private:
    std::ostream& stream_;
    std::ofstream file_;
    std::streambuf* previous_;
};

std::vector<std::string> arguments(const char* program, std::string_view line, std::string proof) {
    const auto separator = line.find('\t');
    std::string formula(line.substr(0, separator));
    std::vector<std::string> result{program};
    if (separator != std::string_view::npos) {
        line.remove_prefix(separator + 1);
        while (true) {
            const auto next = line.find('\t');
            result.emplace_back(line.substr(0, next));
            if (next == std::string_view::npos) {
                break;
            }
            line.remove_prefix(next + 1);
        }
    }
    result.emplace_back("--proof");
    result.push_back(std::move(proof));
    result.push_back(std::move(formula));
    return result;
}
}  // namespace

int solve_batch(const char* program, const char* manifest, const char* output, SolveCommand solve) {
    using Clock = std::chrono::steady_clock;
    try {
        std::ifstream jobs(manifest, std::ios::binary);
        if (!jobs) {
            throw std::runtime_error("could not open batch manifest");
        }
        const std::filesystem::path directory(output);
        if (!std::filesystem::create_directories(directory)) {
            throw std::runtime_error("batch output directory must be new");
        }
        int failure = 0;
        std::size_t item = 0;
        std::string line;
        NativeAffineCache affine_cache;
        while (std::getline(jobs, line)) {
            if (!line.empty() && line.back() == '\r') {
                line.pop_back();
            }
            if (line.empty()) {
                continue;
            }
            const auto destination = directory / std::to_string(++item);
            if (!std::filesystem::create_directory(destination)) {
                throw std::runtime_error("batch output item directory must be new");
            }
            auto args = arguments(program, line, (destination / "proof").string());
            std::vector<char*> argv;
            argv.reserve(args.size());
            for (auto& argument : args) {
                argv.push_back(argument.data());
            }
            const auto start = Clock::now();
            int status;
            {
                StreamOutput model(std::cout, destination / "solver.stdout");
                StreamOutput log(std::cerr, destination / "solver.stderr");
                status = solve(static_cast<int>(argv.size()), argv.data(), start, &affine_cache);
                log.finish();
                model.finish();
            }
            if (status == 2) {
                failure = 2;
            }
            const auto elapsed = std::chrono::duration<double>(Clock::now() - start).count();
            std::cout << "c batch item=" << item << " exit=" << status << " seconds=" << elapsed << '\n';
        }
        if (!jobs.eof() || jobs.bad() || !item) {
            throw std::runtime_error("empty or unreadable batch manifest");
        }
        std::cout.flush();
        return std::cout ? failure : 2;
    } catch (const std::exception& error) {
        std::cerr << "c error " << error.what() << '\n';
        return 2;
    }
}
