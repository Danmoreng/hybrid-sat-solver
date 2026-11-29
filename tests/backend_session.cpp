#include "backend.hpp"

#include <algorithm>
#include <array>
#include <stdexcept>

namespace {
void require(bool condition, const char* message) {
    if (!condition) throw std::runtime_error(message);
}

void scopes_and_refinement() {
    PlainCnfSession session(5, std::array{1}, true, false);
    session.add_clauses(std::array{-1, 4, 0});
    std::vector<int> failed;
    auto result = session.query(std::array{-4}, 0, &failed);
    require(result.status == 20 && result.search.backend_constructions == 1,
            "initial query did not respect its assumptions");
    require(std::ranges::find(failed, 1) != failed.end() && std::ranges::find(failed, -4) != failed.end(),
            "failed core omitted an essential assumption");
    result = session.query(std::array{4}, 0, &failed);
    require(result.status == 10 && result.model[0] == 1 && result.model[3] == 4 && failed.empty(),
            "conditional UNSAT or its failed core leaked into the next query");
    require(result.search.backend_constructions == 0 && result.search.backend_queries == 1,
            "the second query rebuilt the session");
    require(session.query(std::array{-2, 2}, 0).status == 20, "simultaneous opposing assumptions were ignored");
    result = session.query(std::array{-2}, 0);
    require(result.status == 10 && result.model[1] == -2,
            "opposing assumptions were retained across queries");
    session.add_clauses(std::array{-4, 5, 0, -5, 2, 0});
    result = session.query({}, 0);
    require(result.status == 10 && result.model[0] == 1 && result.model[3] == 4 &&
            result.model[4] == 5 && result.model[1] == 2,
            "refinement did not restore an eliminated or previously unused variable");
    require(session.query(std::array{-2}, 0).status == 20, "refinement failed to constrain a later query");
    require(session.query({}, 0).status == 10, "scoped UNSAT changed the monotone base");
}

void limited_queries() {
    constexpr int gate = 21;
    PlainCnfSession session(gate, {}, false, true);
    std::vector<int> cnf;
    const auto pigeon = [](int row, int col) { return 1 + 4 * row + col; };
    for (int row = 0; row < 5; ++row) {
        cnf.push_back(gate);
        for (int col = 0; col < 4; ++col) cnf.push_back(pigeon(row, col));
        cnf.push_back(0);
    }
    for (int col = 0; col < 4; ++col) {
        for (int left = 0; left < 5; ++left) {
            for (int right = left + 1; right < 5; ++right) {
                cnf.insert(cnf.end(), {gate, -pigeon(left, col), -pigeon(right, col), 0});
            }
        }
    }
    session.add_clauses(cnf);
    std::vector<int> failed{gate};
    auto result = session.query(std::array{-gate}, 1, &failed);
    require(result.status == 0 && result.search.conflicts == 1 && failed.empty(),
            "conflict-limited query did not report UNKNOWN correctly");
    result = session.query(std::array{gate}, 0);
    require(result.status == 10 && result.model.back() == gate, "search could not resume after UNKNOWN");
    result = session.query(std::array{-gate}, 0, &failed);
    require(result.status == 20 && failed == std::vector{-gate}, "resumed conditional UNSAT was missed");
    require(session.query(std::array{gate}, 0).status == 10, "conditional proof poisoned the base");
}
}

int main() {
    scopes_and_refinement();
    limited_queries();
}
