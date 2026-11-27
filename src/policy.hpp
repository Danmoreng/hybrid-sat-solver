#pragma once

#include "decomposition.hpp"

namespace policy {
enum class Mode { off, fixed, always, adaptive, adaptive_pivot };
enum class ProgressMode { legacy, always, bounded };
enum class FrobeniusMode { off, fixed, adaptive, ryzen };

struct Decision {
    parity::Mode algebra = parity::Mode::off;
    decomposition::Mode components = decomposition::Mode::off;
    const char* reason;
    std::size_t sampled_clauses = 0;
    std::size_t parity_rows = 0;
    std::size_t covered_clauses = 0;
};

Decision select(Mode mode, const Cnf& original);

struct Progress {
    bool share = false, recover = false, walk = false, parity_graph = false;
    std::size_t clauses = 0, complete_gates = 0, ascending_gates = 0, repeated_pairs = 0;
};

Progress plan_progress(ProgressMode mode, const Cnf& original, parity::Mode algebra);

struct FrobeniusPlan {
    bool recover = false, affine = false, parity_graph = false, miter = false;
};
FrobeniusPlan plan_frobenius(FrobeniusMode mode, const Cnf& original, const Decision& sample);
}
