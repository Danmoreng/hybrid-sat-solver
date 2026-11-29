#pragma once

#include <chrono>

struct NativeAffineCache;
using SolveCommand = int (*)(int, char**, std::chrono::steady_clock::time_point, NativeAffineCache*);

int solve_batch(const char* program, const char* manifest, const char* output, SolveCommand solve);
