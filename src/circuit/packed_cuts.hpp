#pragma once

#include "circuit/circuit.hpp"

namespace circuit::packed_detail {

struct AigReplacement {
    std::array<Signal, 3> pins{};
    PackedFusion operation = PackedFusion::off;
};

struct AigCover {
    std::vector<AigReplacement> replacements;
    std::vector<bool> live;
};

AigCover cover_aig(const Graph& graph, PackedFusion fusion, PackedStats& stats);

}  // namespace circuit::packed_detail
