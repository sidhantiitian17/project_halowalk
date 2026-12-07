"""G4C / G5S post-hoc scorers and shared helpers on small synthetic artifacts (no namespaces, no real measurements)."""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


g4 = _load("g4c_score", "experiments/g4-correction/score.py")
g5 = _load("g5s_score", "experiments/g5-starvation/score.py")
g45 = _load("g45_helpers", "scenarios/g45.py")

KEY = ["tcp", "10.0.0.10", 41443, "10.9.0.2", 443]


def flows(cls="bulk", tin="Best Effort", override=None, key=KEY):
    return {"t": 1.0, "flows": [{"key": key, "cls": cls, "tin": tin, "override": override}]}


def g4_run(tmp, *, latency=0.4, status=200, voice=(100, 400), corrected_tin="Voice", expired_tin="Best Effort",
           expired_override=None, mis_cls="other", with_expired=True):
    d = Path(tmp)
    (d / "flows_misclassified.json").write_text(json.dumps(flows(mis_cls)))
    (d / "flows_corrected.json").write_text(json.dumps(flows("call", corrected_tin, "call")))
    if with_expired:
        (d / "flows_expired.json").write_text(json.dumps(flows("bulk", expired_tin, expired_override)))
    g = {"heur_size_acts": "default", "flow": KEY, "complete": True, "expires_at": 130.0, "t_corrected": 110.0 + latency,
         "voice_pkts_before_after": list(voice), "t_expired": 131.0,
         "override": {"request": {"flow": KEY, "cls": "call", "ttl": 20}, "t_post": 109.9, "t_ret": 110.0,
                      "status": status, "body": json.dumps({"applied": status == 200, "tin": "Voice"})}}
    (d / "meta.json").write_text(json.dumps({"g4c": g}))
    return d


def test_g4c_pass(tmp_path):
    r = g4.score_run(g4_run(tmp_path))
    assert r["overall"] == "PASS" and r["b"]["latency_s"] == 0.4 and r["b"]["voice_pkts_increase"] == 300
    assert r["c"]["seconds_after_expires_at"] == 1.0


@pytest.mark.parametrize("kw,part", [
    ({"latency": 2.5}, "b"), ({"voice": (100, 100)}, "b"), ({"status": 409}, "b"), ({"corrected_tin": "Best Effort"}, "b"),
    ({"mis_cls": "call"}, "a"), ({"expired_tin": "Voice"}, "c"), ({"expired_override": "call"}, "c"),
    ({"with_expired": False}, "c")])
def test_g4c_each_criterion_can_fail(tmp_path, kw, part):
    r = g4.score_run(g4_run(tmp_path, **kw))
    assert r["overall"] == "FAIL" and not r[part]["pass"]
    assert all(r[k]["pass"] for k in "abc" if k != part)


def test_g4c_latency_boundary_and_missing_meta(tmp_path):
    assert g4.score_run(g4_run(tmp_path, latency=2.0))["b"]["pass"]
    empty = tmp_path / "e"
    empty.mkdir()
    assert g4.score_run(empty)["overall"] == "FAIL"
    assert g4.find_runs([tmp_path]) == [tmp_path]


def test_helpers_g5s_family_and_map_elements():
    assert [g45.g5s_ipv6(r) for r in (1, 2, 3, 4, 5, 6, 1401, 1403, 1404, 1406)] == [False] * 3 + [True] * 3 + [False] * 2 + [True] * 2
    assert g45.g5s_addr("gamer", False) == "10.0.0.11" and g45.g5s_addr("tv1", True) == "fd00::12"
    text = json.dumps({"nftables": [{"map": {"name": "dev4", "elem": [
        [{"elem": {"val": "10.0.0.11", "timeout": 60, "expires": 59}}, 4], ["10.0.0.12", 4]]}}]})
    assert g45.map_elements(text) == ["10.0.0.11", "10.0.0.12"]
    assert g45.map_elements(json.dumps({"nftables": [{"map": {"name": "dev4"}}]})) == []
    assert g45.map_elements("not json") is None


def g5_run(tmp, *, victim=5.0, dips=(), statuses=(200, 200), rej=(409, 409, 422), late=0.5, poll_to=None, seen=True):
    d = Path(tmp)
    ivs = [{"sum": {"start": float(s), "end": s + 1.0, "bits_per_second": (0.2 if s in dips else victim) * 1e6}}
           for s in range(70)]
    (d / "bulk.json").write_text(json.dumps({"intervals": ivs}))
    ips = ["10.0.0.11", "10.0.0.12"]
    exps = [160.0, 160.5]
    grants = [{"status": st, "body": json.dumps({"applied": st == 200}), "t_ret": 100.0, "expires_at": e, "device_ip": ip}
              for st, e, ip in zip(statuses, exps, ips)]
    polls = [{"t": 100.5, "present": ips if seen else []}]
    t = 101.0
    while t <= (poll_to or 170.0):
        polls.append({"t": t, "present": ips if t < max(exps) + late - 0.5 else []})
        t += 0.5
    (d / "override_map_polls.jsonl").write_text("\n".join(json.dumps(p) for p in polls))
    names = ("third_override", "third_lease", "ttl_too_big")
    meta = {"g5s": {"family": "ipv4", "link": [40, 20], "grants": grants, "polls_file": "override_map_polls.jsonl",
                    "rejections": [{"name": n, "status": s, "body": "{}"} for n, s in zip(names, rej)]}}
    (d / "meta.json").write_text(json.dumps(meta))
    return d


def test_g5s_pass(tmp_path):
    r = g5.score_run(g5_run(tmp_path))
    assert r["overall"] == "PASS" and r["a"]["min_mbit"] == 5.0
    assert all(o["lateness_s"] <= 2.0 for o in r["c"]["overrides"])


def test_g5s_goodput_gaps(tmp_path):
    ok = g5.score_run(g5_run(tmp_path, dips={20, 21, 40}))
    assert ok["a"]["pass"] and ok["a"]["longest_run_below_floor_s"] == 2 and ok["a"]["intervals_below_floor"] == 3
    bad = g5.score_run(g5_run(tmp_path, dips={20, 21, 22}))
    assert not bad["a"]["pass"] and bad["overall"] == "FAIL"
    assert g5.score_run(g5_run(tmp_path, dips=set(range(3))))["a"]["pass"]       # inside the 5 s warm-up


@pytest.mark.parametrize("kw,part", [
    ({"rej": (200, 409, 422)}, "b"), ({"rej": (409, 409, 200)}, "b"), ({"rej": (409, 409, 409)}, "b"),
    ({"late": 3.0}, "c"), ({"poll_to": 161.0}, "c"), ({"seen": False}, "setup"), ({"statuses": (200, 409)}, "setup")])
def test_g5s_each_criterion_can_fail(tmp_path, kw, part):
    r = g5.score_run(g5_run(tmp_path, **kw))
    assert r["overall"] == "FAIL" and not r[part]["pass"]


def test_g5s_find_runs_and_empty(tmp_path):
    d = g5_run(tmp_path)
    assert g5.find_runs([tmp_path]) == [d]
    e = tmp_path / "x"
    e.mkdir()
    assert g5.score_run(e)["overall"] == "FAIL"
    assert g5.main([str(d)]) == 0


def test_g5s_missing_link_fails_instead_of_zero_floor():
    assert g5.score_goodput([(s, 50.0) for s in range(30)], g5.floor_mbit(0))["pass"] is False
    assert g5.floor_mbit(40) == 2.0
