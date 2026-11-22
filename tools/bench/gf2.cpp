// Optional GF(2) kernel comparison against M4RI. See the experiment report.
#include "algebra/xor.hpp"

#include <m4ri/m4ri.h>

#include <algorithm>
#include <array>
#include <chrono>
#include <iomanip>
#include <iostream>
#include <memory>
#include <random>
#include <stdexcept>
#include <string_view>

namespace {
using Clock = std::chrono::steady_clock;
using Outcome = std::pair<std::size_t, bool>;
using Dense = std::unique_ptr<mzd_t, decltype(&mzd_free)>;

Outcome dense_reduce(const mzd_t* input, std::size_t cols) {
    const Dense work(mzd_copy(nullptr, input), mzd_free);
    const auto rank = mzd_echelonize(work.get(), 1);
    bool inconsistent = rank > 0 && mzd_read_bit(work.get(), rank - 1, cols);
    for (std::size_t col = 0; inconsistent && col < cols; ++col) {
        inconsistent = !mzd_read_bit(work.get(), rank - 1, col);
    }
    return {rank - inconsistent, inconsistent};
}

double timed_batch(const auto& run, Outcome expect) {
    const auto start = Clock::now();
    std::size_t count = 0;
    do {
        if (run() != expect) {
            throw std::runtime_error("GF(2) outcome differs");
        }
        ++count;
    } while (Clock::now() - start < std::chrono::milliseconds(210));
    return std::chrono::duration<double, std::micro>(Clock::now() - start).count() / count;
}

void benchmark(std::size_t rows, std::size_t cols, unsigned density, unsigned seed, bool raw = false) {
    std::mt19937 random(seed);
    std::vector<parity::Row> input(rows);
    const Dense dense(mzd_init(rows, cols + 1), mzd_free);
    for (std::size_t row = 0; row < rows; ++row) {
        parity::toggle(input[row].origins, row);
        for (std::size_t col = 0; col < cols; ++col) {
            const bool value = row == rows - 1
                ? parity::bit(input[0].variables, col) != parity::bit(input[1].variables, col)
                : random() % 100 < density;
            if (value) {
                parity::toggle(input[row].variables, col);
                mzd_write_bit(dense.get(), row, col, true);
            }
        }
        input[row].rhs = row == rows - 1 ? (input[0].rhs != input[1].rhs) != bool(seed % 2)
                                        : bool(random() % 2);
        mzd_write_bit(dense.get(), row, cols, input[row].rhs);
    }
    const auto expected = dense_reduce(dense.get(), cols);
    const auto packed_run = [&] {
        const auto result = parity::reduce(input, cols);
        return Outcome{result.rank, result.inconsistent};
    };
    const auto dense_run = [&] { return dense_reduce(dense.get(), cols); };
    std::array<double, 5> packed{}, m4ri{};
    for (std::size_t batch = 0; batch < packed.size(); ++batch) {
        if (batch % 2) {
            m4ri[batch] = timed_batch(dense_run, expected);
            packed[batch] = timed_batch(packed_run, expected);
        } else {
            packed[batch] = timed_batch(packed_run, expected);
            m4ri[batch] = timed_batch(dense_run, expected);
        }
    }
    if (raw) {
        for (std::size_t batch = 0; batch < packed.size(); ++batch) {
            std::cout << rows << ',' << cols << ',' << density << ',' << seed << ',' << expected.first
                      << ',' << expected.second << ',' << batch + 1 << ',' << packed[batch] << ',' << m4ri[batch] << '\n';
        }
        return;
    }
    std::ranges::sort(packed);
    std::ranges::sort(m4ri);
    std::cout << rows << ',' << cols << ',' << density << ',' << seed << ',' << expected.first
              << ',' << expected.second << ',' << packed[2] << ',' << m4ri[2] << '\n';
}
}

int main(int argc, char** argv) {
    std::cout << std::fixed << std::setprecision(3)
              << "rows,columns,generation_density_pct,seed,rank,inconsistent,";
    if (argc == 2 && std::string_view(argv[1]) == "--holdout") {
        std::cout << "batch,packed_us,m4ri_us\n";
        benchmark(44, 72, 12, 120127, true);
        benchmark(76, 112, 27, 120128, true);
        benchmark(144, 144, 49, 120131, true);
        benchmark(244, 248, 66, 120132, true);
        return 0;
    }
    if (argc != 1) {
        return 2;
    }
    std::cout << "packed_us,m4ri_us\n";
    benchmark(32, 64, 6, 64130);
    benchmark(64, 96, 18, 64131);
    benchmark(128, 128, 50, 64132);
    benchmark(256, 256, 50, 64133);
}
