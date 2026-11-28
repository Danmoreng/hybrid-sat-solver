#!/usr/bin/env bash
set -euo pipefail
mode=${1:-}
case "$mode" in
  holdouts|mixed|public|competition) ;;
  *) printf '%s\n' 'Usage: bash tools/bench/post_release_campaign.sh holdouts|mixed|public|competition' >&2; exit 2 ;;
esac
out=results/post-release
source "$out/m50-profile.env"
TZ=Europe/Berlin date
df -h /
base='release build/post-release-reference/hybrid-sat --frobenius=ryzen'
candidate="candidate $final_binary --frobenius=ryzen"
bench=(taskset -c 5 python3 tools/bench/frobenius.py run)
hold=benchmarks/post-release/holdout.json
legacy=benchmarks/frobenius/ryzen-fresh-direct-holdout.json
cutoff=$(TZ=Europe/Berlin date -d 'today 22:40' +%s)

bounded() {
  local max=$1 available
  shift
  available=$(( cutoff - $(date +%s) ))
  if (( available < 300 )); then
    printf '%s\n' 'The daily cutoff prevents a fresh benchmark block.' >&2
    return 75
  fi
  if (( max > available )); then max=$available; fi
  timeout --signal=INT --kill-after=15s "${max}s" "$@"
}

select_cases() {
  python3 - "$1" "$2" <<'PY'
import json, sys
from pathlib import Path
for case in json.loads(Path(sys.argv[1]).read_text()):
    mode = sys.argv[2]
    suffix = Path(case["path"]).suffix
    if (mode == "unsat" and case.get("expected") == "UNSAT" or
        mode == "aig" and suffix in {".aig", ".aag"} or
        mode == "cnf" and suffix == ".cnf" and case.get("expected", "SAT") == "SAT"):
        print(case["id"])
PY
}

measure_mixed() {
  bounded 2600 "${bench[@]}" mixed "$out/m50-mixed-general" --cpu 5 --timeout 30 --repetitions 1 \
    --variant "$base" --variant "$candidate $final_general_flags --packed-wall-ms=30000" > "$out/m50-mixed-general.log"
  python3 tools/bench/frobenius.py export "$out/m50-mixed-general.csv" "$out/m50-mixed-general"
}

probe_skipped_widths() {
  local track=$1 flags=$2
  local -a skipped
  mapfile -t skipped < <(python3 - "$out/m50-public.csv" "$track" <<'PYTHON'
import csv, sys
with open(sys.argv[1]) as source:
    for row in csv.DictReader(source):
        if row["track"] == sys.argv[2] and row["variant"] == "candidate" and row["event"] == "SKIPPED":
            print(int(row["case"][1:]))
PYTHON
  )
  if (( ${#skipped[@]} )); then
    bounded "$(( ${#skipped[@]} * 500 + 60 ))" "${bench[@]}" "$track" "$out/m50-frontier-$track" "${skipped[@]}" \
      --cpu 5 --timeout 300 --repetitions 1 --variant "$candidate $flags --packed-wall-ms=300000" \
      > "$out/m50-frontier-$track.log"
    python3 tools/bench/frobenius.py export "$out/m50-frontier-$track.csv" "$out/m50-frontier-$track"
  fi
}

if [[ "$mode" == holdouts ]]; then
  mapfile -t aigs < <(select_cases "$hold" aig)
  mapfile -t cnfs < <(select_cases "$hold" cnf)
  mapfile -t unsat < <(select_cases "$hold" unsat)
  (( ${#aigs[@]} + ${#cnfs[@]} + ${#unsat[@]} == 25 ))
  bounded 3200 "${bench[@]}" fresh "$out/m50-holdout-aig" "${aigs[@]}" --cases-file "$hold" \
    --cpu 5 --timeout 75 --repetitions 1 --variant "$base" \
    --variant "$candidate $final_aig_flags --packed-wall-ms=75000" > "$out/m50-holdout-aig.log"
  bounded 3200 "${bench[@]}" fresh "$out/m50-holdout-cnf" "${cnfs[@]}" --cases-file "$hold" \
    --cpu 5 --timeout 75 --repetitions 1 --variant "$base" \
    --variant "$candidate $final_cnf_flags --packed-wall-ms=75000" > "$out/m50-holdout-cnf.log"
  bounded 650 "${bench[@]}" mixed "$out/m50-holdout-unsat" "${unsat[@]}" --cases-file "$hold" \
    --cpu 5 --timeout 75 --repetitions 1 --variant "$base" \
    --variant "$candidate $final_cnf_flags --packed-wall-ms=75000" > "$out/m50-holdout-unsat.log"
  mapfile -t aigs < <(select_cases "$legacy" aig)
  mapfile -t cnfs < <(select_cases "$legacy" cnf)
  (( ${#aigs[@]} + ${#cnfs[@]} == 18 ))
  bounded 750 "${bench[@]}" fresh "$out/m50-legacy-aig" "${aigs[@]}" --cases-file "$legacy" \
    --cpu 5 --timeout 10 --repetitions 1 --variant "$base" \
    --variant "$candidate $final_aig_flags --packed-wall-ms=10000" > "$out/m50-legacy-aig.log"
  bounded 750 "${bench[@]}" fresh "$out/m50-legacy-cnf" "${cnfs[@]}" --cases-file "$legacy" \
    --cpu 5 --timeout 10 --repetitions 1 --variant "$base" \
    --variant "$candidate $final_cnf_flags --packed-wall-ms=10000" > "$out/m50-legacy-cnf.log"
  python3 tools/bench/frobenius.py export "$out/m50-holdouts.csv" "$out"/m50-{holdout-aig,holdout-cnf,holdout-unsat,legacy-aig,legacy-cnf}
elif [[ "$mode" == mixed ]]; then
  measure_mixed
elif [[ "$mode" == public ]]; then
  measure_mixed
  bounded 19900 "${bench[@]}" cnf "$out/m50-cnf" --cpu 5 --timeout 300 --repetitions 1 --stop 3 \
    --variant "$base" --variant "$candidate $final_cnf_flags --packed-wall-ms=300000" > "$out/m50-cnf.log"
  bounded 19900 "${bench[@]}" aig "$out/m50-aig" --cpu 5 --timeout 300 --repetitions 1 --stop 3 \
    --variant "$base" --variant "$candidate $final_aig_flags --packed-wall-ms=300000" > "$out/m50-aig.log"
  python3 tools/bench/frobenius.py export "$out/m50-public.csv" "$out"/m50-{mixed-general,cnf,aig}
  bounded 3800 "${bench[@]}" cnf "$out/m50-comparators" 4 8 --cpu 5 --timeout 300 --repetitions 3 \
    --variant "$base" --variant "$candidate $final_cnf_flags --packed-wall-ms=300000" \
    --variant 'kissat kissat' --variant 'cryptominisat cryptominisat' > "$out/m50-comparators.log"
  python3 tools/bench/frobenius.py export "$out/m50-comparators.csv" "$out/m50-comparators"
elif [[ "$mode" == competition ]]; then
  if [[ ! -s "$out/m50-mixed-general.csv" ]]; then
    measure_mixed
  fi
  if [[ -f "$out/m50-mixed/run.json" && ! -f "$out/m50-mixed-frontier.csv" ]]; then
    python3 tools/bench/frobenius.py export "$out/m50-mixed-frontier.csv" "$out/m50-mixed"
  fi
  if [[ -f "$out/m50-cnf/run.json" && -f "$out/m50-aig/run.json" ]]; then
    python3 tools/bench/frobenius.py export "$out/m50-public.csv" "$out"/m50-{mixed-general,cnf,aig}
    probe_skipped_widths cnf "$final_cnf_flags"
    probe_skipped_widths aig "$final_aig_flags"
  fi
  TZ=Europe/Berlin date
  df -h / /dev/shm
  jobs=()
  for cpu in {0..5}; do
    bounded 5150 taskset -c "$cpu" python3 tools/bench/post_release_competition.py run \
      "$out/competition-inputs" "$out/m50-competition/cpu-$cpu" --baseline build/post-release-reference/hybrid-sat \
      --candidate "$final_binary" --candidate-flags="$final_general_flags --frobenius=ryzen --packed-wall-ms=300000" \
      --cpu "$cpu" --shard "$cpu" --shards 6 > "$out/m50-competition-cpu-$cpu.log" & jobs+=("$!")
  done
  rc=0
  for job in "${jobs[@]}"; do wait "$job" || rc=1; done
  (( rc == 0 ))
  python3 tools/bench/post_release_competition.py export "$out/m50-competition.csv" "$out"/m50-competition/cpu-{0..5}
fi
