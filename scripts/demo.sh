#!/usr/bin/env bash
# Run the HALO-Walk v2 demonstration in a disposable guest.
set -euo pipefail

usage() {
    cat <<'EOF'
Usage: scripts/demo.sh [--stages LIST] [--dry-run] [--i-know]

Stages: S1 (C0,C1,C3), S2 (C1,C2U,C3), S4, S6, S7 (C3).
Use a comma-separated list, optionally selecting arms with S1:C3,S2:C2U.
The default runs all stages once, in the order above.
--dry-run  Print the plan without root, prerequisite checks or writes.
--i-know   Confirm this is a disposable or dedicated Linux host if VM detection fails.
PYTHON     Interpreter to use (default: .venv/bin/python if present, otherwise python3).
EOF
}

die() {
    printf '%s\n' "$*" >&2
    exit 1
}

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
stages=S1,S2,S4,S6,S7
dry_run=0
acknowledged=0
while (($#)); do
    case $1 in
        --stages)
            (($# >= 2)) || die '--stages requires a comma-separated list.'
            stages=${2^^}
            shift 2
            ;;
        --dry-run) dry_run=1; shift ;;
        --i-know) acknowledged=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *) die "Unknown argument: $1. See --help." ;;
    esac
done

# Per-run timeouts include rig and controller startup. The full run also has a shared time budget.
cells=(S1:C0:60 S1:C1:60 S1:C3:60 S2:C1:130 S2:C2U:130 S2:C3:130 S4:C3:85 S6:C3:85 S7:C3:65)
[[ $stages =~ ^[A-Z0-9:]+(,[A-Z0-9:]+)*$ ]] || die "Invalid stage list: $stages. See --help."
IFS=, read -r -a selectors <<< "$stages"
for selector in "${selectors[@]}"; do
    found=0
    for cell in "${cells[@]}"; do
        if [[ ${cell%%:*} == "$selector" || ${cell%:*} == "$selector" ]]; then
            found=1
            break
        fi
    done
    ((found)) || die "Unknown stage or arm: $selector. See --help."
done
selected=()
for cell in "${cells[@]}"; do
    for selector in "${selectors[@]}"; do
        if [[ ${cell%%:*} == "$selector" || ${cell%:*} == "$selector" ]]; then
            selected+=("$cell")
            break
        fi
    done
done

python=${PYTHON:-python3}
if [[ -z ${PYTHON:-} && -x $repo/.venv/bin/python ]]; then
    python=$repo/.venv/bin/python
fi
reset=(timeout --kill-after=2s 5s "$repo/rig/rig_down.sh")
dashboard=http://10.0.0.1:8080/ui

show_command() {
    printf '  '
    printf '%q ' "$@"
    printf '\n'
}

if ((dry_run)); then
    printf 'Dry run. RUN_DIR will be a new directory under %s/demo/runs/.\n' "$repo"
    printf '  cp -R %q/{halo,rig,scenarios,Makefile} "$RUN_DIR/"\n' "$repo"
    printf '  timeout --kill-after=2s 20s make -B -C "$RUN_DIR"\n'
    show_command "${reset[@]}"
    printf '  cd "$RUN_DIR"\n'
    for cell in "${selected[@]}"; do
        IFS=: read -r scenario arm limit <<< "$cell"
        show_command timeout --kill-after=5s "${limit}s" "$python" scenarios/run.py "$scenario" "$arm" 1
        show_command "${reset[@]}"
    done
    printf '  cd %q\n' "$repo"
    printf '  timeout --kill-after=2s 25s %q -m analysis.score_packet --root "$RUN_DIR/results" --out "$RUN_DIR/report"\n' "$python"
    printf '  timeout --kill-after=2s 10s %q scripts/demo_report.py "$RUN_DIR"\n' "$python"
    show_command "${reset[@]}"
    printf 'Dashboard during C3 runs (inside the rig LAN): %s\n' "$dashboard"
    exit 0
fi

((EUID == 0)) || die 'The live demo requires root inside a disposable VM or dedicated machine.'
[[ $(uname -s) == Linux ]] || die 'The live demo requires Linux.'
if ((!acknowledged)) && ! systemd-detect-virt --vm --quiet; then
    die 'No VM detected. Use a disposable Linux VM or pass --i-know on a dedicated test machine.'
fi
for command in ip tc nft iperf3 conntrack curl ping ethtool sysctl pkill modprobe make cc flock timeout; do
    command -v "$command" >/dev/null || die "Missing command: $command. See docs/SETUP.md."
done
python=$(command -v -- "$python") || die 'Python interpreter not found. See docs/SETUP.md.'
[[ $python == /* ]] || python=$PWD/$python
# The harness interpolates its source and interpreter paths in shell commands.
[[ $repo =~ ^[a-zA-Z0-9_./+-]+$ && $python =~ ^[a-zA-Z0-9_./+-]+$ ]] ||
    die 'Use a checkout and Python path containing only letters, digits, dots, underscores, slashes, plus signs or hyphens.'
for module in sch_cake sch_htb sch_netem ifb nf_tables nf_conntrack nf_conntrack_netlink nfnetlink_log act_ctinfo veth bridge; do
    modprobe --dry-run "$module" || die "Kernel feature unavailable: $module. See docs/SETUP.md."
done

umask 077
exec 8>/run/halo-demo.lock
flock -n 8 || die 'Another HALO demo is running in this guest.'
mkdir -p "$repo/demo/runs"
run_dir=$(mktemp -d "$repo/demo/runs/$(date -u +%Y%m%dT%H%M%SZ)-XXXXXX")
printf 'Evidence directory: %s\n' "$run_dir"
mkdir -p "$run_dir"/{results/raw,logs}
export MPLCONFIGDIR=$run_dir/matplotlib
export PYTHONDONTWRITEBYTECODE=1
export RIG_NAT=1 RIG_XTRAFFIC=0 RIG_ISPJITTER_MS=0 RIG_BUF_BYTES=1500000
unset HALO_STATE HALO_API_TOKENS HALO_API_TOKEN HALO_LABELS
export HALO_API_BIND=10.0.0.1 no_proxy=10.0.0.1

(
    uname -a
    tc -V
    nft --version
    iperf3 --version
    conntrack -V
    "$python" -VV
    timeout 20s "$python" - <<'PY'
import fastapi, matplotlib, numpy, uvicorn

for module in (fastapi, matplotlib, numpy, uvicorn):
    print(f"{module.__name__}=={module.__version__}")
PY
) > "$run_dir/logs/platform.log" 2>&1 || die "Python or network prerequisites failed. See $run_dir/logs/platform.log."
cp -R "$repo"/{halo,rig,scenarios,Makefile} "$run_dir/"
# Rebuild the sentinel for the guest, even if the source tree contains a host build.
timeout --kill-after=2s 20s make -B -C "$run_dir" > "$run_dir/logs/build.log" 2>&1 ||
    die "Sentinel build failed. See $run_dir/logs/build.log."

cleanup() {
    local status=$?
    if ! "${reset[@]}" >> "$run_dir/logs/reset.log" 2>&1; then
        printf 'Final rig reset failed. See %s/logs/reset.log.\n' "$run_dir" >&2
        status=1
    fi
    exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
"${reset[@]}" >> "$run_dir/logs/reset.log" 2>&1 || die "Initial rig reset failed. See $run_dir/logs/reset.log."

printf 'Dashboard during C3 runs: %s (inside the rig LAN).\n' "$dashboard"
printf 'scenario\tconfig\tstatus\n' > "$run_dir/stages.tsv"
cd "$run_dir"
reset_failed=0
for cell in "${selected[@]}"; do
    IFS=: read -r scenario arm limit <<< "$cell"
    log="logs/$scenario-$arm.log"
    remaining=$((840 - SECONDS))
    if ((reset_failed || remaining <= 0)); then
        status='Skipped after reset failure or time limit'
    else
        ((limit <= remaining)) || limit=$remaining
        printf '[%s %s] Running (log %s/%s)\n' "$scenario" "$arm" "$run_dir" "$log"
        if timeout --kill-after=5s "${limit}s" "$python" scenarios/run.py "$scenario" "$arm" 1 > "$log" 2>&1 8>&-; then
            status=Completed
        else
            status="Scenario exited $?"
        fi
        if ! "${reset[@]}" >> logs/reset.log 2>&1; then
            reset_failed=1
            status="$status, rig reset failed"
        fi
    fi
    printf '%s\t%s\t%s\n' "$scenario" "$arm" "$status" >> stages.tsv
    printf '[%s %s] %s\n' "$scenario" "$arm" "$status"
done

cd "$repo"
timeout --kill-after=2s 25s "$python" -m analysis.score_packet --root "$run_dir/results" --out "$run_dir/report" \
    > "$run_dir/logs/score.log" 2>&1 || die "Scoring failed. See $run_dir/logs/score.log."
status=0
timeout --kill-after=2s 10s "$python" scripts/demo_report.py "$run_dir" || status=$?
printf 'Evaluation packet: %s/report/report.md\n' "$run_dir"
exit "$status"
