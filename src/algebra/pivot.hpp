#pragma once

#include "algebra/xor.hpp"

namespace parity {

class PivotProjection {
public:
    PivotProjection(std::span<const Row> equations, std::size_t columns);

    void assign(std::size_t column, bool value);
    void undo(std::size_t column);
    const Row* conflict() const;
    const Row* unit() const;

    std::span<const Row> rows() const { return rows_; }

private:
    static constexpr std::size_t absent = matrix_limit;
    struct Update {
        std::size_t column;
        std::size_t pivot;
        std::size_t replacement;
        bool value;
        Bits changed_rows{};
    };

    std::vector<Row> rows_;
    std::vector<std::size_t> pivots_;
    std::vector<Update> history_;
    std::size_t inconsistent_ = 0;
};

}  // namespace parity
