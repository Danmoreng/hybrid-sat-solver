#pragma once

#include <cstddef>
#include <cstdint>
#include <utility>
#include <vector>

namespace graph {

using Edges = std::vector<std::vector<std::uint32_t>>;

// Labels increase in the topological order of the component DAG.
inline std::vector<std::uint32_t> strongly_connected(const Edges& forward, const Edges& backward) {
    const auto size = forward.size();
    std::vector<bool> seen(size);
    std::vector<std::uint32_t> postorder;
    std::vector<std::pair<std::uint32_t, std::size_t>> dfs;
    for (std::uint32_t node = 0; node < size; ++node) {
        if (seen[node]) {
            continue;
        }
        dfs.emplace_back(node, 0);
        seen[node] = true;
        while (!dfs.empty()) {
            auto& [at, next] = dfs.back();
            if (next == forward[at].size()) {
                postorder.push_back(at);
                dfs.pop_back();
                continue;
            }
            const auto to = forward[at][next++];
            if (!seen[to]) {
                seen[to] = true;
                dfs.emplace_back(to, 0);
            }
        }
    }

    std::vector<std::uint32_t> group(size);
    std::vector<std::uint32_t> stack;
    std::uint32_t next = 0;
    for (auto it = postorder.rbegin(); it != postorder.rend(); ++it) {
        if (group[*it]) {
            continue;
        }
        const auto id = ++next;
        stack.push_back(*it);
        group[*it] = id;
        while (!stack.empty()) {
            const auto at = stack.back();
            stack.pop_back();
            for (const auto to : backward[at]) {
                if (!group[to]) {
                    group[to] = id;
                    stack.push_back(to);
                }
            }
        }
    }
    return group;
}

}  // namespace graph
