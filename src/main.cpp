#include "algebra/anf.hpp"
#include "algebra/pb.hpp"
#include "algebra/xnf.hpp"
#include "backend.hpp"
#include "batch.hpp"
#include "circuit/cardinality.hpp"
#include "circuit/command.hpp"
#include "circuit/recover.hpp"
#include "decomposition.hpp"
#include "counting.hpp"
#include "dimacs.hpp"
#include "input_digest.hpp"
#include "policy.hpp"

#include <algorithm>
#include <array>
#include <charconv>
#include <chrono>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <iterator>
#include <optional>
#include <sstream>
#include <stdexcept>
#include <string_view>

namespace {
using Clock = std::chrono::steady_clock;
enum class GateSharing { off, exact, short_proof };
constexpr auto usage =
    "Usage: hybrid-sat [--xor=off|extract|root|rebuild|trail|pivot|pivot-sparse|pivot-auto] [--native-xor] "
    "[--assume LIT] [--proof FILE] [--proof-format=drat|xor|xor-binary|auto|auto-binary] INPUT\n"
    "Batch input: hybrid-sat --batch MANIFEST NEW_OUTPUT_DIRECTORY\n"
    "Circuit input: --aiger [--packed=auto|off|larger|timed] [--copt=off|hash|rewrite|sweep|auto] (--expect INDEX=BIT | --miter FILE)\n"
    "Circuit evaluation: --packed-kernel=graph|compact|grouped|wide|wide-grouped|avx2|avx2-grouped|avx512|avx512-grouped\n"
    "Ternary evaluation: --packed-kernel=avx512-ternary-grouped|avx512vl-ternary-grouped\n"
    "Packed diagnostics: --packed-interval=START:COUNT (AIGER or large CNF recovery) [--packed-disable-avx512]\n"
    "Adaptive Frobenius packed search: --packed-max-free=N (up to 32, default 20) [--packed-fold-parity]\n"
    "Packed code generation: --packed-codegen=off|auto|avx2|avx512\n"
    "AVX-512 result forwarding experiment: --packed-codegen-residents=0|1|2|4|8|16|24|28\n"
    "AVX-512 short displacement experiment: --packed-codegen-bases=0..8\n"
    "Packed loop: --packed-loop=auto|original|incremental|batched [--packed-loop-profile]\n"
    "AIG crossover experiment: --packed-aig-crossover=combined|early-jit\n"
    "Packed counter order: --packed-search-order=ascending|bit-reversed\n"
    "Interval policy: --packed-interval-policy=diagnostic|production\n"
    "Generated plan schedule: --packed-order=auto|grouped|source|locality|reuse [--packed-codegen-forward]\n"
    "Scratch-slot reuse: --packed-slot-reuse=lifo|lowest\n"
    "Additional AIG cuts: --packed-aig-luts=off|count|select|ternary\n"
    "AIG cut planner: --packed-cut-planner=rows|lookup|bounded [--packed-cut-profile]\n"
    "Packed CNF fusion: --packed-fuse=off|maj3|xor3|both\n"
    "Packed direct AIG fusion: --packed-aig-fuse=off|maj3|xor3|both|auto\n"
    "Packed budget policy: --packed-budget-mode=forecast|fixed [--packed-wall-ms=N]\n"
    "Adaptive Frobenius budget ceiling: --packed-budget-ms=N (200–285000, default 900)\n"
    "Allow a long search for eligible wide generated plans: --packed-frontier (requires --packed-wall-ms)\n"
    "Log coarse packed evaluation progress: --packed-progress\n"
    "Circuit arithmetic: --arithmetic-proof FILE (independently checkable AIGER miter certificate)\n"
    "ANF: --anf-input [--anf=off|elimlin|xl2|xl3|gb-graded|gb-lex|factor] [--emit-anf-trace FILE]\n"
    "Cardinality: --card-input [--card=sequential|totalizer|network|bdd|binary]\n"
    "Weighted constraints: --pb-input [--pb=off|slack|carry|cuts] [--emit-pb-trace FILE]\n"
    "Parity disjunctions: --xnf-input [--xnf=separate|shared|resolve] [--emit-xnf-trace FILE]\n"
    "XOR observation: --xor-observation=all|active|gated [--xor-component-stats]\n"
    "Decomposition: --decompose=off|exact|symbolic|separator|cached|frontier|symmetry|abstraction|cubes|frontier-ordered|abstraction-incremental|abstraction-rebuild|cubes-incremental|cubes-rebuild|cached-normalized|conditioned-components|adaptive-cubes|deletion-backdoor\n"
    "CNF gate recovery: --cnf-circuit=off|word|wide|xor|mux|cone|large\n"
    "CNF recovery detection: --cnf-recovery-detection=prefix|shape|sampled\n"
    "Recovered CNF clause audit: --cnf-recovery-audit\n"
    "Recovered primary-input units: --cnf-recovery-pins=on|off\n"
    "Large CNF recovery index: --cnf-recovery-index=separate|shared|keyed|keyed-shared|compact|compact-support\n"
    "CNF arithmetic certificates: --cnf-arithmetic=off|miter\n"
    "Identical DIMACS AND gates: --cnf-share=off|exact|short\n"
    "Fully reconstructed small circuits: --cnf-cubes=off|covered\n"
    "CNF counting refutation: --counting=auto|off\n"
    "Direct AIG encoding: --aig-encode=lazy|eager\n"
    "Timing diagnostics: --timing [--cnf-io=legacy|reserved|buffered|buffered-reserved]\n"
    "Selection: --policy=off|fixed|always|adaptive|adaptive-pivot\n"
    "Frobenius benchmark profiles: --frobenius=off|fixed|adaptive|ryzen\n"
    "Specialist scheduling: --progress=legacy|always|bounded\n"
    "CDCL experiments: [--cdcl-conflicts=N] --cdcl-chrono=off|backend --branching=cdcl|algebraic\n"
    "Local search: --local-search=backend|disabled|initial-small|initial-large|adaptive|4cnf-walk|4cnf-phases|4cnf-resume\n"
    "Oversized XOR experiment: --xor-split=root\n"
    "XOR extraction index: --xor-extract=tree|flat\n"
    "Degree-two XOR components: --xor-graph=off|degree-two\n"
    "Fully affine DIMACS: --affine=off|sparse|packed [--affine-decision=sparse|packed|auto|session]\n"
    "Mixed native CNF-XOR witness search: --affine-reduce=sparse|packed\n"
    "Circuit artifacts: --emit-view FILE --emit-cnf FILE --emit-aig FILE [--compile-only]\n";

parity::Mode parse_mode(std::string_view mode) {
    constexpr std::array names{"off", "extract", "root", "rebuild", "trail", "pivot", "pivot-sparse", "pivot-auto"};
    for (std::size_t index = 0; index < names.size(); ++index) {
        if (mode == names[index]) {
            return static_cast<parity::Mode>(index);
        }
    }
    throw std::runtime_error("unknown XOR mode");
}

int parse_literal(std::string_view text) {
    int literal;
    const auto [end, error] = std::from_chars(text.data(), text.data() + text.size(), literal);
    if (error != std::errc{} || end != text.data() + text.size() || !literal) {
        throw std::runtime_error("invalid assumption literal");
    }
    return literal;
}

std::size_t parse_packed_number(std::string_view text, std::size_t minimum, std::size_t maximum,
                               std::string_view option) {
    std::size_t number;
    const auto [end, error] = std::from_chars(text.data(), text.data() + text.size(), number);
    if (error != std::errc{} || end != text.data() + text.size() || number < minimum || number > maximum) {
        throw std::runtime_error(std::string(option) + " requires an integer in [" +
                                 std::to_string(minimum) + ", " + std::to_string(maximum) + "]");
    }
    return number;
}

void log_packed_stats(const circuit::PackedStats& stats, bool witness, double seconds) {
    const auto requested = circuit::packed_kernel_names[static_cast<unsigned>(stats.requested_kernel)];
    const auto executed = stats.executed_kernel
        ? circuit::packed_kernel_names[static_cast<unsigned>(*stats.executed_kernel)] : "none";
    std::cerr << "c packed_stats batches=" << stats.batches << " witness=" << witness
              << " seconds=" << seconds << " stop=" << stats.stop
              << " support=" << stats.support << " free_inputs=" << stats.free_inputs
              << " fixed_inputs=" << stats.fixed_inputs << " words_per_batch=" << stats.words_per_batch << " assignments=" << stats.assignments
              << " node_visits=" << stats.node_visits
              << " deadline_checks=" << stats.deadline_checks << " loop_timing_samples=" << stats.loop_timing_samples
              << " input_update_ns=" << stats.input_update_ns << " deadline_read_ns=" << stats.deadline_read_ns << " scratch_slots=" << stats.scratch_slots
              << " scratch_mod64=" << stats.scratch_mod64
              << " plan_gates=" << stats.plan_gates << " fused_maj3=" << stats.fused_majority
              << " fused_xor3=" << stats.fused_parity3
              << " aig_majority_cuts=" << stats.aig_majority_cuts << " aig_parity_cuts=" << stats.aig_parity_cuts
              << " aig_select_cuts=" << stats.aig_select_cuts << " aig_removed_gates=" << stats.aig_removed_gates
              << " aig_cut_seconds=" << stats.aig_cut_seconds
              << " aig_extra_lut_removed=" << stats.aig_extra_lut_removed
              << " aig_extra_lut_pairs=" << stats.aig_extra_lut_pairs
              << " aig_extra_select_removed=" << stats.aig_extra_select_removed
              << " aig_luts_applied=" << stats.aig_luts_applied
              << " aig_cut_bound_skips=" << stats.aig_cut_bound_skips
              << " aig_lift_calls=" << stats.aig_lift_calls << " aig_lift_sample_ns=" << stats.aig_lift_sample_ns
              << " aig_savings_calls=" << stats.aig_savings_calls
              << " aig_savings_sample_ns=" << stats.aig_savings_sample_ns
              << " code_bytes=" << stats.generated_bytes << " codegen_seconds=" << stats.codegen_seconds
              << " forward_loads=" << stats.forward_loads << " forward_stores=" << stats.forward_stores
              << " jit_loads=" << stats.avx512_codegen.loads << " jit_stores=" << stats.avx512_codegen.stores
              << " jit_copies=" << stats.avx512_codegen.copies << " jit_folded=" << stats.avx512_codegen.folded
              << " jit_final_stores=" << stats.avx512_codegen.final_stores << " jit_spills=" << stats.avx512_codegen.spills
              << " jit_bases=" << stats.avx512_codegen.bases
              << " jit_peak_residents=" << stats.avx512_codegen.peak_residents
              << " jit_disp8=" << stats.avx512_codegen.disp8 << " jit_disp32=" << stats.avx512_codegen.disp32
              << " reuse_1=" << stats.reuse_distance[0] << " reuse_4=" << stats.reuse_distance[1]
              << " reuse_16=" << stats.reuse_distance[2]
              << " plan_seconds=" << stats.plan_seconds << " eval_seconds=" << stats.evaluation_seconds
              << " avx2=" << stats.avx2 << " avx512=" << stats.avx512
              << " requested_kernel=" << requested << " executed_kernel=" << executed
              << " isa_fallback=" << stats.isa_fallback << " budget_ms=" << stats.budget_ms
              << " folded_parity=" << stats.folded_parity
              << " budget_limit_ms=" << stats.budget_limit_ms << " frontier_budget=" << stats.frontier_budget
              << " forecast_seconds=" << stats.forecast_seconds
              << " sample_assignments_s=" << stats.sampled_assignments_per_second
              << " max_free_inputs=" << stats.max_free_inputs
              << " search_order=" << circuit::packed_search_order_names[static_cast<unsigned>(stats.search_order)]
              << " gate_schedule=" << circuit::packed_order_names[static_cast<unsigned>(stats.gate_schedule)]
              << " witness_counter=" << (stats.witness_counter ? std::to_string(*stats.witness_counter) : "-") << '\n';
}

void log_packed_input_order(const auto& variables, int offset = 0) {
    std::cerr << "c packed_input_order variables=";
    bool first = true;
    for (const auto variable : variables) {
        if (!first) std::cerr << ',';
        first = false;
        std::cerr << variable + offset;
    }
    std::cerr << '\n';
}

void print_packed_interval(const circuit::PackedInterval& interval, const circuit::PackedStats& stats) {
    if (stats.stop != "interval") {
        throw std::runtime_error("packed interval failed: " + std::string(stats.stop.empty() ? "recovery" : stats.stop));
    }
    std::cout << "c packed_interval begin=" << interval.begin << " count=" << stats.assignments
              << " hits=" << stats.interval_hits << " checksum=" << stats.interval_checksum << '\n';
}

void log_recovery_phases(const circuit::RecoveryPhases& phases) {
    std::cerr << "c recovery_phases collect_us=" << phases.collect_us << " index_us=" << phases.index_us
              << " and_orientation_us=" << phases.and_orientation_us
              << " triple_index_us=" << phases.triple_index_us
              << " combined_recognition_us=" << phases.combined_recognition_us << " majority_us=" << phases.majority_us
              << " mux_us=" << phases.mux_us << " parity_index_us=" << phases.parity_index_us
              << " parity_orientation_us=" << phases.parity_orientation_us << " cover_us=" << phases.cover_us
              << " orientation_attempts=" << phases.orientation_attempts
              << " orientation_resolved=" << phases.orientation_resolved
              << " order_us=" << phases.order_us << " lift_us=" << phases.lift_us
              << " validate_us=" << phases.validate_us << " shared_index=" << phases.shared_index
              << " keyed_sort=" << phases.keyed_sort << '\n';
}

int solve_command(int argc, char** argv, Clock::time_point entry, NativeAffineCache* affine_cache) {
    if (argc == 2 && std::string_view(argv[1]) == "--help") {
        std::cout << usage;
        return 0;
    }
    if (argc < 2) {
        std::cerr << usage;
        return 2;
    }
    try {
        SolveOptions options;
        bool timing = false, buffered = false, reserve_literals = false, lazy_aig_encoding = true;
        auto decompose = decomposition::Mode::off;
        std::optional<policy::Mode> selection;
        auto progress = policy::ProgressMode::legacy;
        auto frobenius = policy::FrobeniusMode::off;
        circuit::Command circuit_input;
        bool native_anf = false, native_card = false, card_selected = false;
        bool native_pb = false, pb_selected = false;
        bool native_xnf = false;
        auto packed = circuit::PackedLimit::legacy;
        auto packed_kernel = circuit::PackedKernel::graph;
        circuit::PackedPolicy packed_policy;
        std::optional<std::size_t> packed_wall_ms;
        bool packed_frontier = false;
        bool packed_enabled = true;
        bool explicit_packed = false, explicit_kernel = false;
        bool early_aig_crossover = false, explicit_aig_fusion = false;
        bool counting = true;
        bool input_cubes = false;
        auto recovery_index = circuit::RecoveryIndex::separate;
        bool explicit_recovery_index = false;
        auto recovery_detection = policy::RecoveryDetection::sampled;
        std::optional<bool> cnf_arithmetic;
        auto share = GateSharing::off;
        auto recovery = circuit::Recovery::wide;
        std::optional<xnf::Mode> xnf_method;
        auto pb_method = pb::Method::off;
        bool explicit_xor = false, explicit_decomposition = false;
        bool explicit_recovery = false, explicit_sharing = false, explicit_graph = false, explicit_affine = false;
        bool affine_reduce = false;
        auto card_method = cardinality::Encoding::sequential;
        anf::Method anf_method = anf::Method::off;
        std::string_view proof_format;
        for (int index = 1; index + 1 < argc; ++index) {
            const std::string_view token(argv[index]);
            if (token.starts_with("--cnf-circuit=")) {
                constexpr std::array names{"off", "word", "wide", "xor", "mux", "cone", "large"};
                const auto match = std::ranges::find(names, token.substr(14));
                if (match == names.end()) throw std::runtime_error("unknown CNF gate recovery mode");
                recovery = static_cast<circuit::Recovery>(match - names.begin());
                explicit_recovery = true;
            } else if (token.starts_with("--cnf-recovery-detection=")) {
                constexpr std::array names{"prefix", "shape", "sampled"};
                const auto match = std::ranges::find(names, token.substr(token.find('=') + 1));
                if (match == names.end()) throw std::runtime_error("unknown CNF recovery detection mode");
                recovery_detection = static_cast<policy::RecoveryDetection>(match - names.begin());
            } else if (token == "--cnf-recovery-audit") {
                packed_policy.audit_recovered_clauses = true;
            } else if (token.starts_with("--cnf-recovery-pins=")) {
                const auto value = token.substr(token.find('=') + 1);
                if (value != "on" && value != "off") throw std::runtime_error("unknown recovered input pin policy");
                packed_policy.pin_recovered_inputs = value == "on";
            } else if (token.starts_with("--cnf-recovery-index=")) {
                constexpr std::array modes{"separate", "shared", "keyed", "keyed-shared", "compact", "compact-support"};
                const auto found = std::ranges::find(modes, token.substr(21));
                if (found == modes.end()) throw std::runtime_error("unknown CNF recovery index mode");
                recovery_index = static_cast<circuit::RecoveryIndex>(found - modes.begin());
                explicit_recovery_index = true;
            } else if (token == "--cnf-arithmetic=miter" || token == "--cnf-arithmetic=off") {
                cnf_arithmetic = token == "--cnf-arithmetic=miter";
            } else if (token == "--counting=off" || token == "--counting=auto") {
                counting = token == "--counting=auto";
            } else if (token == "--cnf-cubes=off" || token == "--cnf-cubes=covered") {
                input_cubes = token == "--cnf-cubes=covered";
            } else if (token.starts_with("--cnf-share=")) {
                constexpr std::array modes{"off", "exact", "short"};
                const auto found = std::ranges::find(modes, token.substr(12));
                if (found == modes.end()) {
                    throw std::runtime_error("unknown CNF sharing mode");
                }
                share = static_cast<GateSharing>(found - modes.begin());
                explicit_sharing = true;
            } else if (token.starts_with("--frobenius=")) {
                constexpr std::array modes{"off", "fixed", "adaptive", "ryzen"};
                const auto match = std::ranges::find(modes, token.substr(12));
                if (match == modes.end()) throw std::runtime_error("unknown Frobenius profile");
                frobenius = static_cast<policy::FrobeniusMode>(match - modes.begin());
            } else if (token.starts_with("--progress=")) {
                constexpr std::array modes{"legacy", "always", "bounded"};
                const auto found = std::ranges::find(modes, token.substr(11));
                if (found == modes.end()) throw std::runtime_error("unknown specialist scheduling mode");
                progress = static_cast<policy::ProgressMode>(found - modes.begin());
            } else if (token == "--timing") {
                timing = true;
            } else if (token.starts_with("--aig-encode=")) {
                const auto value = token.substr(token.find('=') + 1);
                if (value != "lazy" && value != "eager") throw std::runtime_error("unknown direct AIG encoding mode");
                lazy_aig_encoding = value == "lazy";
            } else if (token.starts_with("--cnf-io=")) {
                const auto mode = token.substr(token.find('=') + 1);
                if (mode != "legacy" && mode != "reserved" && mode != "buffered" && mode != "buffered-reserved") {
                    throw std::runtime_error("unknown CNF reader mode");
                }
                buffered = mode.starts_with("buffered");
                reserve_literals = mode.ends_with("reserved");
            } else if (token.starts_with("--packed-loop=")) {
                constexpr std::array names{"auto", "original", "incremental", "batched"};
                const auto found = std::ranges::find(names, token.substr(token.find('=') + 1));
                if (found == names.end()) throw std::runtime_error("unknown packed evaluation loop");
                packed_policy.loop = static_cast<circuit::PackedLoop>(found - names.begin());
            } else if (token == "--packed-loop-profile") {
                packed_policy.profile_loop = true;
            } else if (token.starts_with("--packed-kernel=")) {
                explicit_kernel = true;
                const auto& kernels = circuit::packed_kernel_names;
                const auto match = std::ranges::find(kernels, token.substr(16));
                if (match == kernels.end()) throw std::runtime_error("unknown packed evaluation kernel");
                packed_kernel = static_cast<circuit::PackedKernel>(match - kernels.begin());
            } else if (token == "--packed-disable-avx512") {
                packed_policy.disable_avx512 = true;
            } else if (token == "--packed-fold-parity") {
                packed_policy.fold_parity = true;
            } else if (token.starts_with("--packed-codegen=")) {
                constexpr std::array names{"off", "auto", "avx2", "avx512"};
                const auto found = std::ranges::find(names, token.substr(17));
                if (found == names.end()) throw std::runtime_error("unknown packed code generation mode");
                packed_policy.codegen = static_cast<circuit::PackedCodegen>(found - names.begin());
            } else if (token.starts_with("--packed-codegen-residents=")) {
                const auto value = token.substr(token.find('=') + 1);
                constexpr std::array names{"0", "1", "2", "4", "8", "16", "24", "28"};
                constexpr std::array<std::size_t, names.size()> limits{0, 1, 2, 4, 8, 16, 24, 28};
                const auto found = std::ranges::find(names, value);
                if (found == names.end()) throw std::runtime_error("unknown AVX-512 resident limit");
                packed_policy.codegen_residents = limits[found - names.begin()];
            } else if (token.starts_with("--packed-codegen-bases=")) {
                const auto value = token.substr(token.find('=') + 1);
                if (value.size() != 1 || value[0] < '0' || value[0] > '8') {
                    throw std::runtime_error("AVX-512 address base count must be in 0..8");
                }
                packed_policy.codegen_bases = static_cast<std::size_t>(value[0] - '0');
            } else if (token == "--packed-codegen-forward") {
                packed_policy.codegen_forward = true;
            } else if (token.starts_with("--packed-aig-crossover=")) {
                const auto value = token.substr(token.find('=') + 1);
                if (value != "combined" && value != "early-jit") throw std::runtime_error("unknown AIG crossover policy");
                early_aig_crossover = value == "early-jit";
            } else if (token.starts_with("--packed-search-order=")) {
                const auto& names = circuit::packed_search_order_names;
                const auto found = std::ranges::find(names, token.substr(token.find('=') + 1));
                if (found == names.end()) throw std::runtime_error("unknown packed search order");
                packed_policy.search_order = static_cast<circuit::PackedSearchOrder>(found - names.begin());
            } else if (token.starts_with("--packed-interval-policy=")) {
                const auto value = token.substr(token.find('=') + 1);
                if (value != "diagnostic" && value != "production") throw std::runtime_error("unknown packed interval policy");
                packed_policy.interval_production_policy = value == "production";
            } else if (token.starts_with("--packed-order=")) {
                const auto& names = circuit::packed_order_names;
                const auto found = std::ranges::find(names, token.substr(15));
                if (found == names.end()) throw std::runtime_error("unknown packed plan schedule");
                packed_policy.order = static_cast<circuit::PackedOrder>(found - names.begin());
            } else if (token.starts_with("--packed-slot-reuse=")) {
                const auto value = token.substr(token.find('=') + 1);
                if (value != "lifo" && value != "lowest") throw std::runtime_error("unknown scratch-slot reuse policy");
                packed_policy.lowest_scratch_slot = value == "lowest";
            } else if (token.starts_with("--packed-cut-planner=")) {
                constexpr std::array names{"rows", "lookup", "bounded"};
                const auto found = std::ranges::find(names, token.substr(token.find('=') + 1));
                if (found == names.end()) throw std::runtime_error("unknown AIG cut planner");
                packed_policy.cut_planner = static_cast<circuit::PackedCutPlanner>(found - names.begin());
            } else if (token.starts_with("--packed-aig-luts=")) {
                constexpr std::array names{"off", "count", "select", "ternary"};
                const auto found = std::ranges::find(names, token.substr(token.find('=') + 1));
                if (found == names.end()) throw std::runtime_error("unknown additional AIG cut mode");
                packed_policy.aig_luts = static_cast<circuit::AigLutMode>(found - names.begin());
            } else if (token == "--packed-cut-profile") {
                packed_policy.profile_cuts = true;
            } else if (token.starts_with("--packed-fuse=") || token.starts_with("--packed-aig-fuse=")) {
                constexpr std::array names{"off", "maj3", "xor3", "both"};
                const auto value = token.substr(token.find('=') + 1);
                const bool aig_fusion = token.starts_with("--packed-aig-");
                if (aig_fusion && value == "auto") {
                    explicit_aig_fusion = false;
                    packed_policy.aig_fusion = circuit::PackedFusion::both;
                } else {
                    const auto found = std::ranges::find(names, value);
                    if (found == names.end()) throw std::runtime_error("unknown packed gate fusion mode");
                    explicit_aig_fusion |= aig_fusion;
                    auto& fusion = aig_fusion ? packed_policy.aig_fusion : packed_policy.fusion;
                    fusion = static_cast<circuit::PackedFusion>(found - names.begin());
                }
            } else if (token.starts_with("--packed-interval=")) {
                const auto value = token.substr(18);
                const auto separator = value.find(':');
                if (separator == std::string_view::npos) {
                    throw std::runtime_error("--packed-interval requires START:COUNT");
                }
                constexpr auto maximum = std::size_t{1} << circuit::PackedPolicy::supported_free_inputs;
                packed_policy.interval = circuit::PackedInterval{
                    parse_packed_number(value.substr(0, separator), 0, maximum - 1, "interval start"),
                    parse_packed_number(value.substr(separator + 1), 1, maximum, "interval count")};
            } else if (token.starts_with("--packed-max-free=")) {
                packed_policy.max_free_inputs = parse_packed_number(token.substr(18), 0,
                    circuit::PackedPolicy::supported_free_inputs, "--packed-max-free");
            } else if (token.starts_with("--packed-budget-ms=")) {
                packed_policy.max_budget_ms = parse_packed_number(token.substr(19), circuit::PackedPolicy::min_budget_ms,
                    circuit::PackedPolicy::supported_budget_ms, "--packed-budget-ms");
            } else if (token == "--packed-budget-mode=fixed" || token == "--packed-budget-mode=forecast") {
                packed_policy.fixed_budget = token == "--packed-budget-mode=fixed";
            } else if (token == "--packed-frontier") {
                packed_frontier = true;
            } else if (token == "--packed-progress") {
                packed_policy.progress = true;
            } else if (token.starts_with("--packed-wall-ms=")) {
                packed_wall_ms = parse_packed_number(token.substr(17), 2000, 600'000, "--packed-wall-ms");
            } else if (token.starts_with("--packed=")) {
                explicit_packed = true;
                const auto limit = token.substr(9);
                packed_enabled = limit != "off";
                if (!packed_enabled) packed = circuit::PackedLimit::legacy;
                else if (limit == "auto") packed = circuit::PackedLimit::legacy;
                else if (limit == "larger") packed = circuit::PackedLimit::larger;
                else if (limit == "timed") packed = circuit::PackedLimit::timed;
                else throw std::runtime_error("unknown packed search mode");
            } else if (token.starts_with("--xor=")) {
                options.mode = parse_mode(token.substr(6));
                explicit_xor = true;
            } else if (token.starts_with("--xor-observation=")) {
                constexpr std::array modes{"all", "active", "gated"};
                const auto match = std::ranges::find(modes, token.substr(token.find('=') + 1));
                if (match == modes.end()) throw std::runtime_error("unknown XOR observation mode");
                options.xor_observation = static_cast<parity::Observation>(match - modes.begin());
            } else if (token == "--xor-component-stats") {
                options.xor_component_trace = &std::cerr;
            } else if (token.starts_with("--decompose=")) {
                constexpr std::array names{"off", "exact", "symbolic", "separator", "cached", "frontier",
                                           "symmetry", "abstraction", "cubes", "frontier-ordered",
                                           "abstraction-incremental", "abstraction-rebuild", "cubes-incremental", "cubes-rebuild", "cached-normalized", "conditioned-components", "adaptive-cubes", "deletion-backdoor"};
                const auto match = std::ranges::find(names, token.substr(12));
                if (match == names.end()) {
                    throw std::runtime_error("unknown decomposition mode");
                }
                decompose = static_cast<decomposition::Mode>(match - names.begin());
                explicit_decomposition = true;
            } else if (token.starts_with("--policy=")) {
                constexpr std::array names{"off", "fixed", "always", "adaptive", "adaptive-pivot"};
                const auto match = std::ranges::find(names, token.substr(9));
                if (match == names.end()) {
                    throw std::runtime_error("unknown policy mode");
                }
                selection = static_cast<policy::Mode>(match - names.begin());
            } else if (token == "--card-input") {
                native_card = true;
            } else if (token == "--pb-input") {
                native_pb = true;
            } else if (token.starts_with("--pb=")) {
                constexpr std::array names{"off", "slack", "carry", "cuts"};
                const auto match = std::ranges::find(names, token.substr(5));
                if (match == names.end()) {
                    throw std::runtime_error("unknown pseudo-Boolean mode");
                }
                pb_method = static_cast<pb::Method>(match - names.begin());
                pb_selected = true;
            } else if (token.starts_with("--card=")) {
                constexpr std::array names{"sequential", "totalizer", "network", "bdd", "binary"};
                const auto match = std::ranges::find(names, token.substr(7));
                if (match == names.end()) {
                    throw std::runtime_error("unknown cardinality encoding");
                }
                card_method = static_cast<cardinality::Encoding>(match - names.begin());
                card_selected = true;
            } else if (token == "--anf-input") {
                native_anf = true;
            } else if (token == "--xnf-input") {
                native_xnf = true;
            } else if (token.starts_with("--xnf=")) {
                constexpr std::array modes{"separate", "shared", "resolve"};
                const auto found = std::ranges::find(modes, token.substr(6));
                if (found == modes.end()) {
                    throw std::runtime_error("unknown XNF encoding mode");
                }
                xnf_method = static_cast<xnf::Mode>(found - modes.begin());
            } else if (token.starts_with("--anf=")) {
                constexpr std::array modes{"off", "elimlin", "xl2", "xl3", "gb-graded", "gb-lex", "factor"};
                const auto match = std::ranges::find(modes, token.substr(6));
                if (match == modes.end()) {
                    throw std::runtime_error("unknown ANF mode");
                }
                anf_method = static_cast<anf::Method>(match - modes.begin());
            } else if (token == "--native-xor") {
                options.native = true;
            } else if (token.starts_with("--xor-extract=")) {
                const auto value = token.substr(token.find('=') + 1);
                if (value != "tree" && value != "flat") throw std::runtime_error("unknown XOR extraction index");
                options.extract_index = value == "flat" ? parity::ExtractIndex::flat : parity::ExtractIndex::tree;
            } else if (token == "--xor-split=root") {
                options.split_xor_root = true;
            } else if (token.starts_with("--affine=") || token.starts_with("--affine-decision=") ||
                       token.starts_with("--affine-reduce=")) {
                options.affine_decision = token.starts_with("--affine-decision=");
                affine_reduce = token.starts_with("--affine-reduce=");
                explicit_affine = true;
                const auto value = token.substr(token.find('=') + 1);
                options.affine_cache = options.affine_decision && value == "session" ? affine_cache : nullptr;
                constexpr std::array modes{"off", "sparse", "packed", "auto"};
                const auto match = std::ranges::find(modes, options.affine_decision && value == "session" ? "sparse" : value);
                if (match == modes.end() || ((options.affine_decision || affine_reduce) && match == modes.begin()) ||
                    (!options.affine_decision && match == modes.end() - 1)) {
                    throw std::runtime_error("unknown affine kernel");
                }
                options.affine = static_cast<parity::AffineMode>(match - modes.begin());
            } else if (token == "--xor-graph=off" || token == "--xor-graph=degree-two") {
                options.degree_two = token == "--xor-graph=degree-two";
                explicit_graph = true;
            } else if (token == "--branching=cdcl" || token == "--branching=algebraic") {
                options.algebraic_branching = token == "--branching=algebraic";
            } else if (token.starts_with("--local-search=")) {
                constexpr std::array modes{"backend", "disabled", "initial-small", "initial-large", "adaptive",
                                           "4cnf-walk", "4cnf-phases", "4cnf-resume"};
                const auto found = std::ranges::find(modes, token.substr(15));
                if (found == modes.end()) {
                    throw std::runtime_error("unknown local search mode");
                }
                options.local_search = static_cast<LocalSearch>(found - modes.begin());
            } else if (token.starts_with("--proof-format=")) {
                proof_format = token.substr(15);
                constexpr std::array formats{"drat", "xor", "xor-binary", "auto", "auto-binary"};
                if (std::ranges::find(formats, proof_format) == formats.end()) {
                    throw std::runtime_error("unknown proof format");
                }
            } else if (token.starts_with("--cdcl-conflicts=")) {
                options.conflict_limit = static_cast<std::int64_t>(parse_packed_number(token.substr(token.find('=') + 1),
                    1, std::numeric_limits<int>::max(), "--cdcl-conflicts"));
            } else if (token.starts_with("--cdcl-chrono=")) {
                const auto value = token.substr(14);
                if (value == "off") {
                    options.chronological = ChronologicalBacktracking::off;
                } else if (value == "backend") {
                    options.chronological = ChronologicalBacktracking::backend;
                } else {
                    throw std::runtime_error("unknown CDCL chronological backtracking setting");
                }
            } else if (token == "--proof" && index + 2 < argc) {
                if (options.proof) {
                    throw std::runtime_error("proof output specified twice");
                }
                options.proof = argv[++index];
            } else if (token == "--assume" && index + 2 < argc) {
                options.assumptions.push_back(parse_literal(argv[++index]));
            } else if (!circuit_input.parse(token, index, argc, argv)) {
                throw std::runtime_error(std::string("invalid option: ") + argv[index]);
            }
        }
        if (native_anf && (circuit_input.enabled || !circuit_input.miter.empty() ||
                           !circuit_input.expected.empty() || circuit_input.mode != circuit::Mode::off)) {
            throw std::runtime_error("native ANF equations define their own query");
        }
        if ((card_selected && !native_card) ||
            (native_card && (native_anf || circuit_input.enabled || !circuit_input.miter.empty() ||
                             !circuit_input.expected.empty()))) {
            throw std::runtime_error("cardinality input already defines the source query");
        }
        if ((!native_pb && (pb_selected || !circuit_input.pb_trace.empty())) ||
            (native_pb && (native_anf || native_card || circuit_input.enabled || !circuit_input.miter.empty() ||
                           !circuit_input.expected.empty()))) {
            throw std::runtime_error("weighted constraints already define the source query");
        }
        if ((!native_xnf && (xnf_method || !circuit_input.xnf_trace.empty())) ||
            (native_xnf && (native_anf || native_card || native_pb || circuit_input.enabled ||
                            !circuit_input.miter.empty() || !circuit_input.expected.empty() ||
                            circuit_input.mode != circuit::Mode::off || anf_method != anf::Method::off)) ||
            (!circuit_input.xnf_trace.empty() && xnf_method != xnf::Mode::resolve)) {
            throw std::runtime_error("XNF defines its own source query and resolution trace");
        }
        if (timing) options.backend_trace = &std::cerr;
        const bool aiger = circuit_input.enabled;
        if (early_aig_crossover && !aiger) {
            throw std::runtime_error("--packed-aig-crossover requires direct AIGER input");
        }
        if (explicit_packed && !aiger) {
            throw std::runtime_error("--packed requires --aiger");
        }
        if (explicit_kernel && !aiger) {
            if (frobenius == policy::FrobeniusMode::off && recovery != circuit::Recovery::large) {
                throw std::runtime_error("--packed-kernel requires AIGER or large CNF recovery");
            }
            packed_policy.recovery_kernel = packed_kernel;
        }
        if (packed_policy.interval_production_policy && !packed_policy.interval) {
            throw std::runtime_error("production interval policy requires --packed-interval");
        }
        const bool cnf_interval = packed_policy.interval && !aiger;
        const bool dimacs = !aiger && !native_anf && !native_card && !native_pb && !native_xnf && !options.native;
        if (packed_policy.interval && (options.proof || circuit_input.compile_only)) {
            throw std::runtime_error("--packed-interval cannot emit a proof or compile an artifact");
        }
        if (cnf_interval && (!dimacs || recovery != circuit::Recovery::large || !options.assumptions.empty())) {
            throw std::runtime_error("--packed-interval on CNF requires --cnf-circuit=large and no assumptions");
        }
        if (packed_policy.fusion != circuit::PackedFusion::off &&
            (!dimacs || (recovery != circuit::Recovery::large && frobenius == policy::FrobeniusMode::off))) {
            throw std::runtime_error("--packed-fuse requires large CNF recovery");
        }
        if (packed_policy.aig_luts != circuit::AigLutMode::off &&
            (!aiger || packed_policy.aig_fusion == circuit::PackedFusion::off)) {
            throw std::runtime_error("--packed-aig-luts requires direct AIGER input and --packed-aig-fuse");
        }
        if (packed_policy.aig_fusion != circuit::PackedFusion::off && !aiger) {
            throw std::runtime_error("--packed-aig-fuse requires direct AIGER input");
        }
        packed_policy.ryzen_profile = frobenius == policy::FrobeniusMode::ryzen;
        if (packed_policy.ryzen_profile && !explicit_recovery_index) recovery_index = circuit::RecoveryIndex::compact_support;
        const bool adaptive_frobenius = frobenius == policy::FrobeniusMode::adaptive || packed_policy.ryzen_profile;
        if ((packed_policy.max_free_inputs || packed_policy.max_budget_ms || packed_wall_ms ||
             packed_policy.fixed_budget || packed_frontier) &&
            (!adaptive_frobenius || (aiger && explicit_packed))) {
            throw std::runtime_error("packed support and budget options require the adaptive Frobenius packed search");
        }
        if (packed_policy.codegen_forward && packed_policy.codegen == circuit::PackedCodegen::off) {
            throw std::runtime_error("--packed-codegen-forward requires code generation");
        }
        if (packed_policy.codegen_residents.value_or(0) && (!packed_policy.codegen_forward ||
            packed_policy.codegen == circuit::PackedCodegen::avx2)) {
            throw std::runtime_error("--packed-codegen-residents requires AVX-512 forwarding");
        }
        if (packed_policy.codegen_bases.value_or(0) && (packed_policy.codegen == circuit::PackedCodegen::off ||
            packed_policy.codegen == circuit::PackedCodegen::avx2)) {
            throw std::runtime_error("--packed-codegen-bases requires AVX-512 code generation");
        }
        if (packed_policy.fixed_budget && !packed_policy.max_budget_ms) {
            throw std::runtime_error("fixed packed budget requires --packed-budget-ms");
        }
        if (packed_frontier && (!packed_wall_ms || packed_policy.interval || circuit_input.compile_only ||
                                (!aiger && !dimacs))) {
            throw std::runtime_error("--packed-frontier requires --packed-wall-ms and an AIGER or CNF solve");
        }
        if (packed_wall_ms) {
            const auto fallback_reserve = std::max(std::size_t{1000}, *packed_wall_ms / 4);
            packed_policy.search_deadline = entry + std::chrono::milliseconds(*packed_wall_ms - fallback_reserve);
            if (packed_frontier) {
                const auto frontier_reserve = std::max(std::size_t{15000}, (*packed_wall_ms + 19) / 20);
                packed_policy.frontier_deadline = entry + std::chrono::milliseconds(
                    *packed_wall_ms - std::min(*packed_wall_ms, frontier_reserve));
            }
        }
        if (aiger && frobenius != policy::FrobeniusMode::off) {
            if (!explicit_packed) packed = adaptive_frobenius ? circuit::PackedLimit::adaptive : circuit::PackedLimit::timed;
            if (!explicit_kernel) packed_kernel = circuit::PackedKernel::adaptive;
        }
        circuit_input.enabled |= native_anf || native_card || native_pb || native_xnf;
        const bool factor_anf = anf_method == anf::Method::factor;
        const bool eliminate_anf = anf_method != anf::Method::off && !factor_anf;
        if ((eliminate_anf && !circuit_input.enabled) ||
            (anf_method == anf::Method::off && !circuit_input.anf_trace.empty())) {
            throw std::runtime_error("ANF elimination uses structured input and an optional trace");
        }
        if (factor_anf && !native_anf) {
            throw std::runtime_error("ANF factorization requires native ANF input");
        }
        circuit_input.validate(argv[argc - 1], options.proof);
        if (circuit_input.enabled && options.native) {
            throw std::runtime_error("choose either native CNF-XOR or AIGER");
        }
        if (circuit_input.auto_mode && !aiger) {
            throw std::runtime_error("--copt=auto requires AIGER input");
        }
        if ((options.affine_decision || affine_reduce) && (circuit_input.enabled || native_anf || native_card || native_pb ||
            native_xnf || decompose != decomposition::Mode::off ||
            share != GateSharing::off || input_cubes || selection || frobenius != policy::FrobeniusMode::off)) {
            throw std::runtime_error("explicit affine experiments require direct DIMACS or native CNF-XOR");
        }
        const bool scoped_dimacs = options.native || (!circuit_input.enabled && !options.assumptions.empty());
        if (options.degree_two && !explicit_xor && !selection) {
            options.mode = parity::Mode::root;
        }
        const bool automatic_proof = proof_format == "auto" || proof_format == "auto-binary";
        options.affine_certificate = automatic_proof || (!options.native &&
            (proof_format == "xor" || proof_format == "xor-binary"));
        const bool schedule_frobenius = frobenius != policy::FrobeniusMode::off && !scoped_dimacs && !circuit_input.enabled;
        const bool allow_arithmetic = !scoped_dimacs && !circuit_input.enabled && (!options.proof || automatic_proof);
        const bool force_hybrid = proof_format == "xor" || proof_format == "xor-binary" ||
                                  (selection.has_value() && !automatic_proof);
        options.binary_xor_proof = proof_format == "xor-binary" || proof_format == "auto-binary";
        if (options.proof && (options.mode != parity::Mode::off || scoped_dimacs || force_hybrid) &&
            proof_format == "drat") {
            throw std::runtime_error("this query requires the hybrid XOR certificate format");
        }
        if (options.proof && (share == GateSharing::short_proof || input_cubes) && proof_format == "drat") {
            throw std::runtime_error("the selected CNF method requires a format that allows source proofs");
        }

        const auto start = Clock::now();
        std::ifstream input(argv[argc - 1], std::ios::binary);
        if (!input) {
            throw std::runtime_error("could not open DIMACS input");
        }
        if (options.proof && std::filesystem::exists(options.proof) &&
            std::filesystem::equivalent(options.proof, argv[argc - 1])) {
            throw std::runtime_error("proof output refers to the input file");
        }
        const auto opened = timing ? Clock::now() : start;
        const bool may_bind_certificate = options.proof && (force_hybrid || scoped_dimacs || selection ||
            options.mode != parity::Mode::off || options.affine_decision || decompose != decomposition::Mode::off ||
            share == GateSharing::short_proof || input_cubes || cnf_arithmetic.value_or(false) || schedule_frobenius ||
            progress != policy::ProgressMode::legacy);
        std::string snapshot;
        std::string digest;
        Cnf original;
        circuit::Stats circuit_stats;
        std::size_t primary_inputs = 0;
        std::optional<std::vector<int>> witness;
        double packed_seconds = 0;
        bool packed_attempted = false;
        if (circuit_input.enabled) {
            const bool use_packed = aiger && packed_enabled && !eliminate_anf && !selection && !explicit_xor &&
                                    !explicit_decomposition && !force_hybrid;
            const bool production_aig_search = use_packed && adaptive_frobenius && !options.proof &&
                                               (!packed_policy.interval || packed_policy.interval_production_policy);
            const bool try_aig_crossover = early_aig_crossover && production_aig_search && circuit_input.auto_mode &&
                !circuit_input.compile_only && circuit_input.miter.empty() && circuit_input.expected.size() == 1 &&
                circuit_input.cnf.empty() && circuit_input.aig.empty() && circuit_input.view.empty() &&
                circuit_input.anf_trace.empty() && !explicit_kernel && !explicit_packed &&
                packed_policy.codegen == circuit::PackedCodegen::automatic && !packed_policy.disable_avx512 &&
                packed_policy.aig_luts == circuit::AigLutMode::off && circuit::packed_avx512_codegen_available();
            circuit::PreparationStats preparation{
                .timing = timing,
                .packed_solve = production_aig_search,
                .early_aig_crossover = try_aig_crossover,
            };
            anf::System equations;
            circuit::Graph query_graph;
            if (native_xnf) {
                auto formula = xnf::read(input);
                xnf::require_assumptions(formula, options.assumptions);
                const auto mode = xnf_method.value_or(xnf::Mode::shared);
                const auto steps = mode == xnf::Mode::resolve ? xnf::resolve(formula) : std::vector<xnf::Step>{};
                if (!circuit_input.xnf_trace.empty()) {
                    std::ofstream out(circuit_input.xnf_trace, std::ios::binary);
                    out.exceptions(std::ios::badbit | std::ios::failbit);
                    xnf::write_trace(steps, out);
                    out.close();
                }
                query_graph = xnf::encode(formula, mode, steps);
                circuit_stats.source_nodes = circuit_stats.live_nodes =
                    query_graph.nodes.size() - query_graph.inputs - 1;
                circuit_stats.xor_nodes = std::ranges::count_if(query_graph.nodes, [](const auto& node) {
                    return node.op == circuit::Op::parity;
                });
                std::cerr << "c xnf_stats source_clauses=" << formula.clauses.size()
                          << " resolution_steps=" << steps.size() << '\n';
            } else if (native_anf) {
                equations = anf::read(input);
                anf::require_assumptions(equations, options.assumptions);
                if (factor_anf) {
                    const auto started = std::chrono::steady_clock::now();
                    const auto factors = anf::factor(equations);
                    if (!circuit_input.anf_trace.empty()) {
                        std::ofstream out(circuit_input.anf_trace, std::ios::binary);
                        out.exceptions(std::ios::badbit | std::ios::failbit);
                        anf::write_factors(factors, out);
                        out.close();
                    }
                    const auto elapsed =
                        std::chrono::duration<double>(std::chrono::steady_clock::now() - started).count();
                    std::cerr << "c anf_stats seconds=" << elapsed << " factors=" << factors.size() << '\n';
                    query_graph = anf::encode(equations, factors);
                } else {
                    query_graph = anf::encode(equations);
                }
                circuit_stats.source_nodes = circuit_stats.live_nodes =
                    query_graph.nodes.size() - query_graph.inputs - 1;
            } else if (native_card) {
                const auto graph = cardinality::encode(cardinality::read(input), card_method, options.assumptions);
                query_graph = circuit::optimize(graph, circuit_input.mode, circuit_stats);
            } else if (native_pb) {
                const auto start_pb = std::chrono::steady_clock::now();
                const auto system = pb::read(input);
                const auto trace = pb::derive(system, options.assumptions, pb_method);
                if (!circuit_input.pb_trace.empty()) {
                    std::ofstream out(circuit_input.pb_trace, std::ios::binary);
                    out.exceptions(std::ios::badbit | std::ios::failbit);
                    pb::write_trace(trace, out);
                    out.close();
                }
                const auto graph = pb::encode(system, options.assumptions, trace);
                query_graph = circuit::optimize(graph, circuit_input.mode, circuit_stats);
                const auto elapsed = std::chrono::duration<double>(std::chrono::steady_clock::now() - start_pb).count();
                std::cerr << "c pb_stats seconds=" << elapsed << " steps=" << trace.steps.size() + trace.cut.has_value()
                          << " contradiction=" << trace.contradiction() << " work=" << trace.work
                          << " exhausted=" << trace.exhausted
                          << " carry_clauses=" << std::ranges::count_if(trace.steps, [](const auto& step) {
                                 return step.carry && step.other != 0;
                             }) << " cut_pairs=" << trace.cut_pairs << " overflow_skips=" << trace.overflow_skips << '\n';
            } else {
                query_graph = circuit_input.prepare(input, options.assumptions, circuit_stats, preparation);
            }
            primary_inputs = query_graph.inputs;
            if (eliminate_anf) {
                const auto anf_start = std::chrono::steady_clock::now();
                anf::Trace trace;
                const anf::Limits limits;
                if (!native_anf && query_graph.nodes.size() - query_graph.inputs > limits.rows) {
                    trace.exhausted = true;
                } else {
                    if (!native_anf) {
                        equations = anf::from_circuit(query_graph);
                    }
                    trace = anf::derive(equations, anf_method, limits);
                }
                if (!circuit_input.anf_trace.empty()) {
                    std::ofstream out(circuit_input.anf_trace, std::ios::binary);
                    out.exceptions(std::ios::badbit | std::ios::failbit);
                    anf::write_trace(trace, query_graph.nodes.size(), query_graph.outputs.at(0), out);
                    out.close();
                }
                anf::append_facts(query_graph, trace);
                const auto elapsed = std::chrono::duration<double>(std::chrono::steady_clock::now() - anf_start).count();
                std::cerr << "c anf_stats seconds=" << elapsed << " rows=" << trace.rows.size()
                          << " terms=" << trace.stored_terms << " substitutions=" << trace.substitutions
                          << " facts=" << trace.facts.size() << " passes=" << trace.passes
                          << " exhausted=" << trace.exhausted << " multiplications=" << trace.multiplications
                          << " cones=" << trace.cones << " forecast_bytes=" << trace.forecast_bytes << '\n';
            }
            const bool defer_encoding = lazy_aig_encoding && use_packed && !options.proof &&
                !circuit_input.compile_only && circuit_input.miter.empty() && circuit_input.cnf.empty() &&
                circuit_input.view.empty() && circuit_input.aig.empty() && circuit_input.arithmetic_proof.empty() &&
                circuit_input.anf_trace.empty() && circuit_input.pb_trace.empty() && circuit_input.xnf_trace.empty();
            bool encoded = false;
            double encode_seconds = 0;
            const auto encode_cnf = [&] {
                const auto encode_start = preparation.measured ? Clock::now() : start;
                original = circuit::encode(query_graph, true);
                encoded = true;
                if (preparation.measured) encode_seconds = std::chrono::duration<double>(Clock::now() - encode_start).count();
            };
            const auto emit_circuit = [&] {
                const auto count_start = preparation.measured ? Clock::now() : start;
                const auto dimensions = encoded
                    ? circuit::CnfDimensions{original.variables, static_cast<std::size_t>(std::ranges::count(original.literals, 0))}
                    : circuit::encoded_dimensions(query_graph, true);
                if (preparation.measured) {
                    const auto count_seconds = std::chrono::duration<double>(Clock::now() - count_start).count();
                    std::cerr << "c circuit_seconds read=" << preparation.read_seconds
                              << " query=" << preparation.query_seconds << " optimize=" << preparation.optimize_seconds
                              << " encode=" << encode_seconds << " cnf_count=" << count_seconds
                              << " cnf_materialized=" << encoded << '\n';
                }
                if (!preparation.reason.empty()) {
                    std::cerr << "c copt_decision mode=" << (preparation.selected == circuit::Mode::off ? "off" : "rewrite")
                              << " reason=" << preparation.reason << " free_inputs=" << preparation.free_inputs
                              << " live_gates=" << preparation.live_gates << '\n';
                }
                circuit_input.emit(query_graph, original);
                circuit::log_stats(std::cerr, circuit_stats, dimensions);
            };
            if (!defer_encoding) {
                encode_cnf();
                emit_circuit();
            }
            if (circuit_input.compile_only) return 0;
            if (packed_policy.interval && !use_packed) {
                throw std::runtime_error("packed interval disabled by query options");
            }
            if (use_packed) {
                circuit::PackedStats stats;
                const auto begin = std::chrono::steady_clock::now();
                auto direct_policy = packed_policy;
                direct_policy.early_aig_codegen = preparation.early_aig_codegen;
                if (try_aig_crossover && !explicit_aig_fusion) {
                    direct_policy.aig_fusion = preparation.skip_auto_aig_cuts ? circuit::PackedFusion::off
                                                                            : circuit::PackedFusion::both;
                }
                witness = circuit::packed_witness(query_graph, options.assumptions, stats, packed, packed_kernel,
                                                  direct_policy);
                packed_seconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - begin).count();
                packed_attempted = true;
                log_packed_stats(stats, bool(witness), packed_seconds);
                if (packed_policy.interval || !stats.counter_inputs.empty() || witness) {
                    log_packed_input_order(stats.counter_inputs, 1);
                }
                if (defer_encoding) {
                    if (!witness && !packed_policy.interval) encode_cnf();
                    emit_circuit();
                }
                if (packed_policy.interval) {
                    print_packed_interval(*packed_policy.interval, stats);
                    return 0;
                }
            }
            options.assumptions.clear();
        } else if (may_bind_certificate) {
            if (buffered) {
                snapshot = read_dimacs_snapshot(input);
                original = read_dimacs(std::string_view(snapshot), options.native, reserve_literals);
            } else {
                std::istringstream legacy(std::string(std::istreambuf_iterator<char>(input), {}));
                original = read_dimacs(legacy, options.native, reserve_literals);
                snapshot = std::move(legacy).str();
            }
        } else if (buffered) {
            const auto bytes = read_dimacs_snapshot(input);
            original = read_dimacs(std::string_view(bytes), options.native, reserve_literals);
        } else {
            original = read_dimacs(input, options.native, reserve_literals);
        }
        if (cnf_interval) {
            circuit::RecoveryStats stats;
            circuit::recover_witness(original, recovery, stats, nullptr, false, true, packed_policy, recovery_index);
            if (timing) log_recovery_phases(stats.phases);
            log_packed_stats(stats.packed, false, stats.packed_seconds);
            print_packed_interval(*packed_policy.interval, stats.packed);
            log_packed_input_order(stats.counter_variables);
            if (!stats.interval_fixed_literals.empty()) {
                std::cerr << "c packed_fixed_inputs literals=";
                for (std::size_t i = 0; i < stats.interval_fixed_literals.size(); ++i) {
                    if (i) std::cerr << ',';
                    std::cerr << stats.interval_fixed_literals[i];
                }
                std::cerr << '\n';
            }
            return 0;
        }
        for (const int literal : options.assumptions) {
            if (literal < -original.variables || literal > original.variables) {
                throw std::runtime_error("assumption outside original variables");
            }
        }
        const double parse_seconds =
            std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count() - packed_seconds;
        double selector_seconds = 0;
        std::optional<policy::Decision> sampled;
        if (selection) {
            const auto selector_start = std::chrono::steady_clock::now();
            const auto decision = policy::select(*selection, original);
            sampled = decision;
            if (!explicit_xor) {
                options.mode = decision.algebra;
            }
            if (!explicit_decomposition) {
                decompose = decision.components;
            }
            selector_seconds =
                std::chrono::duration<double>(std::chrono::steady_clock::now() - selector_start).count();
            constexpr std::array xor_names{"off", "extract", "root", "rebuild", "trail", "pivot",
                                           "pivot-sparse", "pivot-auto"};
            constexpr std::array component_names{"off", "exact", "symbolic", "separator", "cached", "frontier",
                                                  "symmetry", "abstraction", "cubes", "frontier-ordered",
                                           "abstraction-incremental", "abstraction-rebuild", "cubes-incremental", "cubes-rebuild", "cached-normalized", "conditioned-components", "adaptive-cubes", "deletion-backdoor"};
            std::cerr << "c policy_stats reason=" << decision.reason
                      << " xor=" << xor_names[static_cast<unsigned>(options.mode)]
                      << " decompose=" << component_names[static_cast<unsigned>(decompose)]
                      << " sampled_clauses=" << decision.sampled_clauses << " parity_rows=" << decision.parity_rows
                      << " covered_clauses=" << decision.covered_clauses
                      << " explicit_xor=" << explicit_xor << " explicit_decompose=" << explicit_decomposition << '\n';
        }
        bool additional_recovery = false;
        if (progress != policy::ProgressMode::legacy && !circuit_input.enabled) {
            const auto begin = Clock::now();
            const auto plan = policy::plan_progress(progress, original, options.mode);
            const bool add_sharing = !scoped_dimacs && plan.share && !explicit_sharing &&
                                     (!options.proof || proof_format != "drat");
            if (add_sharing) share = GateSharing::short_proof;
            additional_recovery = !scoped_dimacs && plan.recover && !explicit_recovery;
            const bool add_walk = !scoped_dimacs && plan.walk &&
                                  (!options.local_search || options.local_search == LocalSearch::adaptive);
            if (add_walk) {
                options.local_search = LocalSearch::four_phases;
                options.bounded_walk = progress == policy::ProgressMode::bounded;
            }
            if (plan.parity_graph && !explicit_graph) options.degree_two = true;
            selector_seconds += std::chrono::duration<double>(Clock::now() - begin).count();
            std::cerr << "c progress_stats mode=" << (progress == policy::ProgressMode::always ? "always" : "bounded")
                      << " sampled=" << plan.clauses << " complete=" << plan.complete_gates
                      << " ascending=" << plan.ascending_gates << " repeated=" << plan.repeated_pairs
                      << " sharing=" << add_sharing << " recovery=" << additional_recovery
                      << " walk=" << add_walk << " parity_graph=" << options.degree_two << '\n';
        }
        policy::FrobeniusPlan frobenius_plan;
        if (schedule_frobenius) {
            const auto begin = Clock::now();
            if (!sampled || (selection != policy::Mode::adaptive && selection != policy::Mode::adaptive_pivot)) {
                sampled = policy::select(policy::Mode::adaptive_pivot, original);
            }
            const auto detection_start = Clock::now();
            frobenius_plan = policy::plan_frobenius(frobenius, original, *sampled,
                explicit_recovery ? policy::RecoveryDetection::prefix : recovery_detection);
            const auto detection_seconds = std::chrono::duration<double>(Clock::now() - detection_start).count();
            if (!explicit_recovery && frobenius_plan.recover) recovery = circuit::Recovery::large;
            if (!explicit_affine && frobenius_plan.affine) options.affine = parity::AffineMode::sparse;
            if (!explicit_graph && frobenius_plan.parity_graph && !(options.proof && proof_format == "drat")) {
                options.degree_two = true;
                if (!selection && !explicit_xor) options.mode = parity::Mode::root;
            }
            selector_seconds += std::chrono::duration<double>(Clock::now() - begin).count();
            std::cerr << "c frobenius_stats recover=" << (recovery == circuit::Recovery::large)
                      << " affine=" << (options.affine != parity::AffineMode::off)
                      << " parity_graph=" << options.degree_two
                      << " miter=" << (allow_arithmetic && cnf_arithmetic.value_or(frobenius_plan.miter))
                      << " sampled=" << sampled->sampled_clauses << " covered=" << sampled->covered_clauses << '\n';
            const auto& scan = frobenius_plan.scan;
            if (scan.reason != std::string_view("not_scanned")) {
                std::cerr << "c recovery_detection reason=" << scan.reason << " seconds=" << detection_seconds
                          << " clauses=" << scan.clauses << " units=" << scan.units << " binaries=" << scan.binaries
                          << " long_clauses=" << scan.long_clauses << " supports=" << scan.supports
                          << " parity3=" << scan.parity3 << " parity4=" << scan.parity4
                          << " complementary=" << scan.complementary << '\n';
            }
        }
        const bool arithmetic_miter = allow_arithmetic && cnf_arithmetic.value_or(frobenius_plan.miter);
        const auto bind_start = std::chrono::steady_clock::now();
        options.hybrid_proof = force_hybrid || scoped_dimacs || options.mode != parity::Mode::off;
        if (options.proof && (options.hybrid_proof || options.affine_decision ||
                              decompose != decomposition::Mode::off || arithmetic_miter ||
                              (!circuit_input.enabled && (share == GateSharing::short_proof || input_cubes)))) {
            if (!snapshot.empty()) {
                digest = input_digest(snapshot);
            } else {
                std::ostringstream encoded;
                circuit::write_cnf(original, encoded);
                digest = input_digest(encoded.view());
            }
            options.digest = digest;
        }
        std::string().swap(snapshot);
        const auto bind_seconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - bind_start).count();
        if (selection || options.binary_xor_proof || options.chronological != ChronologicalBacktracking::compatible) {
            const auto encoding = options.hybrid_proof ? (options.binary_xor_proof ? "hybrid-binary" : "hybrid") : "drat";
            std::cerr << "c proof_stats format="
                      << encoding
                      << " requested=" << bool(options.proof)
                      << " chrono_disabled=" << options.disable_chronological_backtracking() << '\n';
        }
        decomposition::Stats partition;
        SolveResult result{};
        std::vector<int> recovery_phases;
        std::array<int, 2> cube_inputs{};
        const auto arithmetic_start = Clock::now();
        const bool refuted_miter = arithmetic_miter && circuit::refute_cnf_miter(original, options.proof, digest, std::cerr);
        const auto arithmetic_seconds = arithmetic_miter ? std::chrono::duration<double>(Clock::now() - arithmetic_start).count() : 0;
        const bool mixed_recovery = recovery >= circuit::Recovery::xor_gates;
        if (!refuted_miter && !circuit_input.enabled && !scoped_dimacs && decompose == decomposition::Mode::off) {
            const auto begin = std::chrono::steady_clock::now();
            circuit::RecoveryStats stats;
            if (recovery != circuit::Recovery::off && (!options.hybrid_proof || mixed_recovery)) {
                witness = circuit::recover_witness(original, recovery, stats, &recovery_phases, input_cubes,
                                                    adaptive_frobenius, packed_policy, recovery_index);
                if (recovery == circuit::Recovery::large && timing) {
                    log_recovery_phases(stats.phases);
                }
                if (stats.audit) {
                    const auto& audit = *stats.audit;
                    std::cerr << "c recovery_audit defining_clauses=" << audit.defining_clauses
                              << " missing_definitions=" << audit.missing_definitions
                              << " mux_consensus=" << audit.mux_consensus << " other_widths=";
                    for (std::size_t width = 0; width < audit.remaining_by_width.size(); ++width) {
                        if (width) std::cerr << ',';
                        std::cerr << audit.remaining_by_width[width];
                    }
                    std::cerr << '\n';
                }
                if (!stats.packed.stop.empty()) {
                    packed_attempted = true;
                    log_packed_stats(stats.packed, bool(witness), stats.packed_seconds);
                    if (!stats.counter_variables.empty() || witness) log_packed_input_order(stats.counter_variables);
                }
            }
            if (!witness && !stats.cube_inputs.front() && additional_recovery) {
                stats = {};
                witness = circuit::recover_witness(original, circuit::Recovery::mux_gates, stats, &recovery_phases,
                                                    input_cubes);
            }
            cube_inputs = stats.cube_inputs;
            options.recovery_phases = recovery_phases;
            packed_seconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - begin).count();
            if (stats.gates) {
                std::cerr << "c recovered_circuit gates=" << stats.gates << " inputs=" << stats.inputs
                          << " batches=" << stats.batches << " witness=" << bool(witness)
                          << " xor=" << stats.xor_gates << " mux=" << stats.mux_gates
                          << " covered=" << stats.covered << " total=" << stats.total
                          << " majority=" << stats.majority_gates << " driver_conflicts=" << stats.driver_conflicts
                          << " setup_us=" << stats.setup_us << " model_rejected=" << stats.model_rejected
                          << " budget_ms=" << stats.packed.budget_ms
                          << " forecast_us=" << static_cast<std::size_t>(stats.packed.forecast_seconds * 1'000'000)
                          << " phases=" << recovery_phases.size()
                          << " cube_first=" << cube_inputs[0] << " cube_second=" << cube_inputs[1] << '\n';
            }
        }
        if (affine_reduce) {
            circuit::AffineSearchStats stats;
            if (options.native) {
                const auto begin = Clock::now();
                witness = circuit::affine_witness(original, options.assumptions, options.affine, stats);
                packed_seconds += std::chrono::duration<double>(Clock::now() - begin).count();
                packed_attempted |= stats.assignments != 0;
            } else {
                options.affine = parity::AffineMode::off;
            }
            std::cerr << "c affine_reduction stop=" << static_cast<int>(stats.stop) << " rank=" << stats.rank
                      << " coordinates=" << stats.coordinates << " domain=" << stats.domain
                      << " assignments=" << stats.assignments << " nodes=" << stats.nodes
                      << " parameterize_us=" << stats.parameterize_us << " rebuild_us=" << stats.rebuild_us
                      << " enumerate_us=" << stats.enumerate_us << " reconstruct_us=" << stats.reconstruct_us << '\n';
        }
        const auto counting_start = std::chrono::steady_clock::now();
        if (refuted_miter) {
            result.status = 20;
        } else if (witness) {
            if (options.proof) {
                std::ofstream proof;
                proof.exceptions(std::ios::badbit | std::ios::failbit);
                proof.open(options.proof, std::ios::binary);
                proof.close();
            }
            result.status = 10;
            result.model = std::move(*witness);
        } else if (counting && !circuit_input.enabled && !scoped_dimacs && !options.hybrid_proof &&
                   decompose == decomposition::Mode::off &&
                   refute_counting(original, options.proof, timing ? &result.proof_close_seconds : nullptr)) {
            result.status = 20;
            result.solve_seconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - counting_start).count();
            std::cerr << "c counting_stats refuted=1\n";
        } else if (cube_inputs.front()) {
            result = decomposition::solve_input_cubes(original, options, cube_inputs, partition);
        } else {
            std::optional<circuit::SharedCnf> shared;
            double share_seconds = 0;
            if (share != GateSharing::off && !circuit_input.enabled && !scoped_dimacs && !options.hybrid_proof &&
                decompose == decomposition::Mode::off) {
                const auto begin = Clock::now();
                shared = circuit::share_gates(original, options.proof, share == GateSharing::short_proof, options.digest);
                share_seconds = std::chrono::duration<double>(Clock::now() - begin).count();
                if (shared) {
                    options.drat_prefix = shared->proof_prefix;
                    options.recovery_phases = {};
                    std::cerr << "c sharing_stats merged=" << shared->merged
                              << " original_clauses=" << shared->original_clauses
                              << " loaded_clauses=" << shared->loaded_clauses
                              << " prefix_bytes=" << shared->proof_prefix.size()
                              << " closed=" << shared->closed << '\n';
                }
            }
            if (shared && shared->closed) {
                if (options.proof) {
                    std::ofstream proof(options.proof, std::ios::binary);
                    proof.exceptions(std::ios::badbit | std::ios::failbit);
                    proof << shared->proof_prefix;
                    proof.close();
                }
                result.status = 20;
                result.algebra_seconds = share_seconds;
            } else if (decompose != decomposition::Mode::off) {
                result = decomposition::solve(original, options, decompose, partition);
            } else {
                if (packed_attempted) {
                    std::cerr << "c packed_fallback start_seconds="
                              << std::chrono::duration<double>(Clock::now() - entry).count() << '\n';
                }
                result = solve_cnf(shared ? shared->formula : original, options);
                result.algebra_seconds += share_seconds;
            }
            if (shared && result.status == 10) {
                circuit::lift_shared_model(original, *shared, result.model);
            }
        }
        const auto backend_seconds = result.solve_seconds;
        result.solve_seconds += packed_seconds + arithmetic_seconds;
        if (decompose != decomposition::Mode::off || cube_inputs.front()) {
            decomposition::log(std::cerr, partition);
        }
        if (circuit_input.enabled && result.status == 10) {
            result.model.resize(primary_inputs);
        }
        const auto before_output = timing ? Clock::now() : start;
        if (result.status == 10) {
            std::cout << "s SATISFIABLE\n";
            for (std::size_t index = 0; index < result.model.size(); ++index) {
                if (index % 16 == 0) {
                    std::cout << "v";
                }
                std::cout << ' ' << result.model[index];
                if (index % 16 == 15) {
                    std::cout << '\n';
                }
            }
            if (result.model.size() % 16 == 0) {
                std::cout << "v";
            }
            std::cout << " 0\n";
        } else {
            std::cout << (result.status == 20 ? "s UNSATISFIABLE\n" : "s UNKNOWN\n");
        }
        if (timing) {
            std::cout.flush();
            std::cerr << std::setprecision(10) << "c timing entry_ns="
                      << std::chrono::duration_cast<std::chrono::nanoseconds>(entry.time_since_epoch()).count()
                      << " options=" << std::chrono::duration<double>(start - entry).count()
                      << " open=" << std::chrono::duration<double>(opened - start).count()
                      << " proof_close=" << result.proof_close_seconds
                      << " output=" << std::chrono::duration<double>(Clock::now() - before_output).count() << '\n';
        }
        std::cerr << std::setprecision(10) << "c phase_seconds"
                  << " parse=" << parse_seconds << " selector=" << selector_seconds << " bind=" << bind_seconds
                  << " algebra=" << result.algebra_seconds << " load=" << result.load_seconds
                  << " solve_and_proof_close=" << result.solve_seconds << " model=" << result.model_seconds
                  << " backend_solve=" << backend_seconds << '\n';
        if (timing || result.search.backend_constructions || options.local_search) {
            std::cerr << "c cdcl_stats";
            log_search_stats(std::cerr, result.search);
            std::cerr << '\n';
        }
        if (options.mode != parity::Mode::off || options.affine != parity::AffineMode::off) {
            const auto& stats = result.xor_stats;
            std::cerr << "c xor_stats recovered=" << stats.recovered << " extract_us=" << stats.extract_us << " components=" << stats.components
                      << " omitted=" << stats.omitted << " rank=" << stats.rank << " fill_in=" << stats.fill_in
                      << " root_skipped=" << stats.root_skipped << " root_clauses=" << stats.root_clauses << " propagations=" << stats.propagations
                      << " reasons=" << stats.reasons << " conflicts=" << stats.conflicts
                      << " backtracks=" << stats.backtracks << " rebuilds=" << stats.rebuilds
                      << " disabled=" << stats.disabled << " active_initial=" << stats.active_initial
                      << " gated_initial=" << stats.gated_initial << " inactive_initial=" << stats.inactive_initial
                      << " observed_variables=" << stats.observed_variables << " pivot_bases=" << stats.pivot_bases
                      << " pivot_assigns=" << stats.pivot_assigns << " pivot_undos=" << stats.pivot_undos
                      << " pivot_scans=" << stats.pivot_scans
                      << " pivot_index_builds=" << stats.pivot_index_builds << " pivot_index_drops=" << stats.pivot_index_drops
                      << " pivot_index_updates=" << stats.pivot_index_updates
                      << " split_groups=" << stats.split_groups << " split_blocks=" << stats.split_blocks
                      << " split_skipped_rows=" << stats.split_skipped_rows
                      << " decision_suggestions=" << stats.decision_suggestions
                      << " decision_row_scans=" << stats.decision_row_scans
                      << " graph_examined=" << stats.graph_examined
                      << " graph_conflict_rows=" << stats.graph_conflict_rows
                      << " affine_covered=" << stats.affine_covered << " affine_units=" << stats.affine_units
                      << " affine_rows=" << stats.affine_rows << " affine_rank=" << stats.affine_rank
                      << " affine_work=" << stats.affine_work << " affine_terms=" << stats.affine_terms
                      << " affine_storage=" << stats.affine_storage
                      << " affine_status=" << stats.affine_status << " affine_stop=" << static_cast<int>(stats.affine_stop)
                      << " affine_nullity=" << stats.affine_nullity << " affine_provenance_work=" << stats.affine_provenance_work
                      << " affine_provenance_bytes=" << stats.affine_provenance_bytes
                      << " affine_kernel=" << static_cast<int>(stats.affine_kernel)
                      << " affine_base_rows_loaded=" << stats.affine_base_rows_loaded
                      << " affine_base_rows_reused=" << stats.affine_base_rows_reused
                      << '\n';
        }
        std::cout.flush();
        if (!std::cout) {
            throw std::runtime_error("failed to write solver output");
        }
        return result.status;
    } catch (const std::exception& error) {
        std::cerr << "c error " << error.what() << '\n';
        return 2;
    }
}
}  // namespace

int main(int argc, char** argv) {
    const auto entry = Clock::now();
    std::ios::sync_with_stdio(false);
    if (argc > 1 && std::string_view(argv[1]) == "--batch") {
        if (argc != 4) {
            std::cerr << usage;
            return 2;
        }
        return solve_batch(argv[0], argv[2], argv[3], solve_command);
    }
    return solve_command(argc, argv, entry, nullptr);
}
