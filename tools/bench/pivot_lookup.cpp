#include "algebra/pivot.hpp"

#include <algorithm>
#include <array>
#include <chrono>
#include <iomanip>
#include <iostream>
#include <numeric>
#include <random>
#include <stdexcept>

namespace {
using Clock = std::chrono::steady_clock;
using parity::PivotLookup;

struct Fixture {
    const char* name;
    std::size_t rows;
    std::size_t columns;
    std::size_t free_support;
    unsigned seed;
};

struct Timing {
    double init_us = 0;
    double update_us = 0;
};

Timing batch(const Fixture& fixture, const std::vector<parity::Row>& rows,
             const std::vector<std::size_t>& order, PivotLookup lookup) {
    Timing total;
    std::size_t copies = 0;
    const auto start = Clock::now();
    do {
        const auto init_start = Clock::now();
        parity::PivotProjection basis(rows, fixture.columns, lookup);
        const auto update_start = Clock::now();
        for (const auto column : order) {
            basis.assign(column, column % 2 != 0);
        }
        for (auto it = order.rbegin(); it != order.rend(); ++it) {
            basis.undo(*it);
        }
        const auto finish = Clock::now();
        if (basis.conflict() || !std::ranges::equal(rows, basis.rows(), [](const auto& a, const auto& b) {
                return a.variables == b.variables && a.origins == b.origins && a.rhs == b.rhs;
            })) {
            throw std::runtime_error("pivot lookup benchmark failed to restore exact input basis");
        }
        total.init_us += std::chrono::duration<double, std::micro>(update_start - init_start).count();
        total.update_us += std::chrono::duration<double, std::micro>(finish - update_start).count();
        ++copies;
    } while (Clock::now() - start < std::chrono::milliseconds(220));
    return {total.init_us / copies, total.update_us / (copies * order.size() * 2)};
}

void benchmark(const Fixture& fixture) {
    std::mt19937 random(fixture.seed);
    std::vector<parity::Row> rows(fixture.rows);
    std::vector<std::size_t> free(fixture.columns - fixture.rows);
    std::iota(free.begin(), free.end(), fixture.rows);
    for (std::size_t i = 0; i < rows.size(); ++i) {
        auto& row = rows[i];
        parity::toggle(row.variables, i);
        parity::toggle(row.origins, i);
        std::ranges::shuffle(free, random);
        for (std::size_t j = 0; j < fixture.free_support; ++j) {
            parity::toggle(row.variables, free[j]);
        }
        row.rhs = random() % 2;
    }
    std::vector<std::size_t> order(fixture.columns);
    std::iota(order.begin(), order.end(), 0);
    std::ranges::shuffle(order, random);
    order.resize(fixture.columns * 7 / 8);
    constexpr std::array modes{PivotLookup::scan, PivotLookup::indexed, PivotLookup::adaptive};
    constexpr std::array names{"scan", "indexed", "adaptive"};
    for (std::size_t repeat = 0; repeat < 5; ++repeat) {
        for (std::size_t step = 0; step < modes.size(); ++step) {
            const auto mode = (repeat + step) % modes.size();
            const auto result = batch(fixture, rows, order, modes[mode]);
            std::cout << fixture.name << ',' << fixture.rows << ',' << fixture.columns << ','
                      << fixture.free_support << ',' << fixture.seed << ',' << repeat + 1 << ','
                      << names[mode] << ',' << result.init_us << ',' << result.update_us << '\n';
        }
    }
}
}  // namespace

int main() {
    std::cout << std::fixed << std::setprecision(6)
              << "case,rows,columns,free_support,seed,batch,lookup,init_us,update_us\n";
    benchmark({"sparse", 64, 128, 3, 481017});
    benchmark({"medium", 64, 128, 14, 481039});
    benchmark({"dense", 96, 192, 52, 481043});
}
