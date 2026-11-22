#pragma once

#include "dimacs.hpp"

#include <cstddef>

struct WalkResult {
    std::vector<int> assignment;
    std::size_t work = 0, initial = 0, best = 0;
};

WalkResult walk_four_cnf(const Cnf& formula, bool stop_early);
