"""Exercise both deck formats through the public generator command."""

from html.parser import HTMLParser
import json
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]


class DeckParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.slides = []
        self.resources = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "section" and attrs.get("class") == "slide":
            self.slides.append(attrs["id"])
        for attribute in ("src", "href", "srcset"):
            if attribute in attrs:
                self.resources.append(attrs[attribute])


def build(evidence, out):
    subprocess.run(
        [sys.executable, "-m", "analysis.build_deck", "--evidence", str(evidence), "--out", str(out)],
        cwd=ROOT,
        check=True,
    )
    return tuple((out / name).read_bytes() for name in ("index.html", "slides.md"))


def test_deck_without_evidence_is_offline_and_deterministic(tmp_path):
    packet = tmp_path / "absent.json"
    first = build(packet, tmp_path / "output")
    assert first == build(packet, tmp_path / "rebuild")
    html, markdown = (data.decode("utf-8") for data in first)
    deck = DeckParser()
    deck.feed(html)
    assert deck.slides == [f"slide-{n}" for n in range(1, 19)]
    assert not deck.resources
    assert "url(" not in html
    assert "http://" not in html and "https://" not in html
    assert "@media print" in html
    assert "ArrowRight" in html
    assert markdown.count("**Speaker notes**") == len(deck.slides)
    assert "Registered S2 (50→10) median adaptation (s): pending." in html
    assert "Registered S2 (50→10) median adaptation (s): pending." in markdown


def test_deck_reads_a_partial_evidence_packet(tmp_path):
    packet = tmp_path / "evidence.json"
    packet.write_text(json.dumps({
        "confirmatory": {
            "run_ids": ["synthetic-confirm"],
            "scenarios": {
                "S2X": {
                    "complete_runs": {"C3": 8},
                    "primary_metric": "low_phase_added_p99_ms",
                    "primary_summaries": {"C3": {"n": 8, "median": 41.72}},
                    "metric_summaries": {"bulk_goodput_mbps": {"C3": {"n": 8, "median": 71.23}}},
                    "comparisons": {
                        "C3 vs C1": {
                            "metrics": {
                                "low_phase_added_p99_ms": {
                                    "n": 8,
                                    "p_superiority": "1/128",
                                    "hl": "-113.25",
                                    "walsh_interval": ["-120.7", "-84.6"],
                                    "decision": "withheld (incomplete planned blocks)",
                                },
                            },
                        },
                    },
                },
            },
            "acceptance": [{"id": "M4", "scope": "S2", "arm": "C3", "pass": False,
                            "summaries": {"t_adapt_s": {"median": 2.4}}}],
        },
        "m4_decomposition": {"profiles": [{
            "source": "vmlab/m4diag1",
            "profile": "50→10",
            "config": "C3",
            "backlog_at_detection_bytes_median": 134721,
            "adapt_minus_model_s_median": 0.8123,
        }]},
        "traceability": {"records": [{"id": "CS3-CN-02", "status": "VERIFIED (emulation)"}]},
        "exploratory": [{"run_id": "synthetic-exploratory", "detail": "Fixture only"}],
    }), encoding="utf-8")
    first = build(packet, tmp_path / "output")
    assert first == build(packet, tmp_path / "rebuild")
    html, markdown = (data.decode("utf-8") for data in first)
    for page in (html, markdown):
        for literal in (
            "41.72 (n=8)", "71.23 (n=8)", "1/128", "[-120.7, -84.6]",
            "withheld (incomplete planned blocks)", "synthetic-confirm",
            "Registered S2 (50→10) median adaptation (s): 2.4.", "134721", "0.8123",
            "The evidence packet records 1 exploratory entry.", "Confirmatory M6 is pending.",
        ):
            assert literal in page
    assert "<td>1</td><td>0</td><td>0</td><td>0</td><td>0</td>" in html
    assert "| 1 | 0 | 0 | 0 | 0 |" in markdown
