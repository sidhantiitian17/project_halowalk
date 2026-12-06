"""Exercise the demo CLI and reporting without using the live rig."""

import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from analysis.score_packet import score_packet
from test_score_packet import call_run, write_json


ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "scripts/demo.sh"


def dry_run(*args):
    return subprocess.run(["bash", DEMO, "--dry-run", *args], capture_output=True, text=True)


def planned_cells(stdout):
    return [shlex.split(line)[-3:] for line in stdout.splitlines() if "scenarios/run.py" in line]


def test_default_plan_and_shell_syntax():
    subprocess.run(["bash", "-n", DEMO], check=True)
    result = dry_run()
    assert result.returncode == 0, result.stderr
    assert planned_cells(result.stdout) == [
        ["S1", "C0", "1"], ["S1", "C1", "1"], ["S1", "C3", "1"],
        ["S2", "C1", "1"], ["S2", "C2U", "1"], ["S2", "C3", "1"],
        ["S4", "C3", "1"], ["S6", "C3", "1"], ["S7", "C3", "1"],
    ]
    assert "analysis.score_packet" in result.stdout
    assert "demo_report.py" in result.stdout
    assert "http://10.0.0.1:8080/ui" in result.stdout


def test_select_scenarios_and_arms():
    result = dry_run("--stages", "s7,S1:C3,S1:C3")
    assert result.returncode == 0, result.stderr
    assert planned_cells(result.stdout) == [["S1", "C3", "1"], ["S7", "C3", "1"]]


@pytest.mark.parametrize("args", [("--stages",), ("--stages", "S1,"), ("--stages", "S2:C0"), ("--unknown",)])
def test_reject_invalid_stage_lists_and_arguments(args):
    result = dry_run(*args)
    assert result.returncode != 0
    assert "scenarios/run.py" not in result.stdout


@pytest.mark.parametrize("failure", [None, "abort", "missing metric", "exit status"])
def test_demo_summary_from_fake_results(tmp_path, failure):
    results = tmp_path / "results"
    call_run(results, "C0", 1, 20)
    candidate = call_run(results, "C3", 1, 8, complete=failure != "abort")
    if failure == "missing metric":
        write_json(candidate / "bulk.json", {"error": "synthetic traffic generator failure"})
    status = "Scenario exited 124" if failure == "exit status" else "Completed"
    (tmp_path / "stages.tsv").write_text(f"scenario\tconfig\tstatus\nS1\tC0\tCompleted\nS1\tC3\t{status}\n")
    score_packet(results, tmp_path / "report")

    result = subprocess.run([sys.executable, ROOT / "scripts/demo_report.py", tmp_path],
                            capture_output=True, text=True)
    assert result.returncode == int(failure is not None), result.stderr
    summary = (tmp_path / "summary.md").read_text()
    assert "Added call p99 20 ms" in summary
    assert "S1 registered C3 vs C0 C3 — Pending" in summary
    assert "| M12 | Pending |" in summary
    if failure is None:
        assert "Added call p99 8 ms" in summary
    elif failure == "abort":
        assert "aborted (no end event)" in summary
    elif failure == "missing metric":
        assert "Missing measurements (bulk_goodput_mbps)" in summary
    else:
        assert status in summary
