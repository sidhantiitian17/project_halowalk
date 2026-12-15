"""Shared fixtures for the HALO-Walk unit tests.

Runs without root, network namespaces or the VM:
  * HALO_STATE points at a throw-away directory BEFORE any halo module is imported
    (enforcer.STATE_DIR is read at import time; the default /run/halo needs root).
  * HALO_API_TOKEN is a fictitious, obviously-fake token.
  * every test gets a guard that makes any un-mocked subprocess call in halo.* fail loudly,
    so no tc / nft / ip / conntrack command can ever reach the host kernel.
"""
import json, os, re, sys, tempfile, types
from subprocess import TimeoutExpired

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_STATE = tempfile.mkdtemp(prefix="halo_state_")
os.environ["HALO_STATE"] = _STATE
os.environ["HALO_API_TOKEN"] = "EXAMPLE-NOT-A-SECRET-0000"
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
if os.environ.get("HALO_COMPAT") == "1":  # run the API tests against the router's stdlib FastAPI/pydantic subset
    sys.path.insert(0, os.path.join(ROOT, "halo", "compat"))

import pytest  # noqa: E402

FAKE_TOKEN = os.environ["HALO_API_TOKEN"]


class _NoSubprocess(types.SimpleNamespace):
    def run(self, *a, **k):
        raise AssertionError("un-mocked subprocess call from halo code: %r" % (a[0] if a else k))


@pytest.fixture(autouse=True)
def no_real_shell(monkeypatch):
    """safety net: halo.enforcer.sh / controller shadow-check would hit subprocess.run -> forbid it"""
    import halo.enforcer as enf
    guard = _NoSubprocess(PIPE=-1, TimeoutExpired=TimeoutExpired)
    monkeypatch.setattr(enf, "subprocess", guard)
    try:
        import halo.controller as ctl
        monkeypatch.setattr(ctl, "subprocess", guard)
    except Exception:
        pass
    yield


@pytest.fixture
def state_dir(tmp_path, monkeypatch):
    """a fresh per-test STATE_DIR patched into every module that captured it at import time"""
    d = str(tmp_path / "state")
    os.makedirs(d)
    for name in ("halo.owner", "halo.enforcer", "halo.watchdog", "halo.api", "halo.controller"):
        m = sys.modules.get(name)
        if m is not None and hasattr(m, "STATE_DIR"):
            monkeypatch.setattr(m, "STATE_DIR", d)
    return d


class FakeKernel:
    """records every rendered shell command and emulates just enough tc/nft read-back.

    fault modes:
      ignore_change : `tc qdisc change` returns success but the kernel keeps the old rate
                      (models a silently failed / partial apply -> read-back mismatch)
      fail          : regex; matching commands raise RuntimeError like sh(check=True) would
    """
    BW = re.compile(r"dev (\S+) root.*?cake bandwidth (\d+)kbit(.*)$")

    def __init__(self):
        self.calls = []            # (cmd, inp)
        self.qdisc = {}            # dev -> {"mbit":..., "opts":...}
        self.ignore_change = False
        self.fail = None
        self.nft_text = "table inet halo {\n}\n"
        self.gate = None
        self.responses = {}        # regex -> canned stdout (e.g. `ip neigh show`)

    # --- helpers for assertions
    def cmds(self):
        return [c for c, _ in self.calls]

    def inputs(self):
        return [i for _, i in self.calls if i]

    def matching(self, pat):
        return [c for c in self.cmds() if re.search(pat, c)]

    # --- the sh() replacement
    def __call__(self, cmd, check=True, inp=None, timeout=5):
        from halo.enforcer import CommandError
        if isinstance(cmd, (list, tuple)):        # sh(["tc", "-batch", "-"], inp=...) form
            cmd = " ".join(cmd)
        self.calls.append((cmd, inp))
        if self.fail and re.search(self.fail, cmd + " " + (inp or "")):
            if check:
                raise CommandError(cmd, "injected failure")
            return ""
        for pat, out in self.responses.items():
            if re.search(pat, cmd):
                return out
        if cmd.startswith("tc qdisc del") and " root" in cmd:
            self.qdisc.pop(cmd.split()[4], None)
        if cmd.startswith(("tc qdisc replace", "tc qdisc change", "tc qdisc add")):
            m = self.BW.search(cmd)
            if m and not (cmd.startswith("tc qdisc change") and self.ignore_change):
                dev = m.group(1)
                if cmd.startswith("tc qdisc change") and dev not in self.qdisc:
                    raise CommandError(cmd, "RTNETLINK answers: No such file or directory")
                opts = m.group(3).strip() or self.qdisc.get(dev, {}).get("opts", "")
                self.qdisc[dev] = {"mbit": int(m.group(2)) / 1000.0, "opts": opts}
            return ""
        if cmd == "tc -batch -":
            for line in (inp or "").splitlines():
                m = self.BW.search(line)
                if m:
                    self.qdisc[m.group(1)] = {"mbit": int(m.group(2)) / 1000.0, "opts": m.group(3).strip()}
            return ""
        if cmd == "tc -j qdisc show":
            rows = []
            for dev, q in self.qdisc.items():
                words = q["opts"].split()
                opts = {"bandwidth": q["mbit"] * 1e6 / 8, "ingress": "ingress" in words, "nat": "nat" in words,
                        "diffserv": next((w for w in words if w.startswith("diffserv")), None),
                        "flowmode": next((w for w in words if w.startswith("dual-")), None),
                        "fwmark": words[words.index("fwmark") + 1] if "fwmark" in words else "0",
                        "ack-filter": "enabled" if "ack-filter" in words else "disabled"}
                rows.append({"kind": "cake", "dev": dev, "root": True, "handle": "1:", "options": opts})
            return json.dumps(rows)
        m = re.match(r"tc (?:-s )?-j qdisc show dev (\S+) root", cmd)
        if m:
            q = self.qdisc.get(m.group(1))
            if not q:
                return "[]"
            return json.dumps([{"kind": "cake", "dev": m.group(1), "root": True,
                                "options": {"bandwidth": q["mbit"] * 1e6 / 8},
                                "tins": [{"sent_bytes": 10 * i, "backlog_bytes": 0, "drops": i,
                                          "ecn_mark": 0, "peak_delay_us": 100 * i, "avg_delay_us": 50 * i}
                                         for i in range(4)]}])
        m = re.match(r"tc qdisc show dev (\S+) root", cmd)
        if m:
            q = self.qdisc.get(m.group(1))
            return "qdisc cake 1: root bandwidth %dKbit %s" % (q["mbit"] * 1000, q["opts"]) if q else ""
        if cmd == "nft -f -" and inp:
            if inp.startswith("destroy table inet halo\n"):
                self.nft_text = inp.split("\n", 1)[1]
                self.gate = []
            elif inp.startswith("add element inet halo gate"):
                self.gate = [[2, {"jump": {"target": "marks"}}]]
        if cmd == "nft flush map inet halo gate":
            if self.gate is None:
                raise CommandError(cmd, "Error: No such file or directory")
            self.gate = []
        if cmd in ("nft -j list map inet halo gate", "nft -j list table inet halo"):
            if self.gate is None:
                raise CommandError(cmd, "Error: No such file or directory")
            table = {"family": "inet", "table": "halo"}
            objects = [{"map": dict(table, name="gate", type="mark", map="verdict", elem=self.gate)}]
            if cmd.endswith("table inet halo"):
                meta = {"meta": {"key": "mark"}}
                rules = [
                    [{"mangle": {"key": meta, "value": 2}}],
                    [{"vmap": {"key": meta, "data": "@gate"}}],
                    [{"mangle": {"key": {"ct": {"key": "mark"}}, "value": meta}}],
                    [{"match": {"op": "<", "left": {"ct": {"key": "packets"}}, "right": 17}},
                     {"mangle": {"key": meta, "value": {"|": [meta, 256]}}}],
                ]
                objects += [{"table": {"family": "inet", "name": "halo"}},
                            {"chain": dict(table, name="halo_forward", hook="forward", type="filter",
                                           prio=-150, policy="accept")},
                            {"chain": dict(table, name="marks")}]
                objects += [{"rule": dict(table, chain="halo_forward", expr=rule)} for rule in rules]
            return json.dumps({"nftables": objects})
        if cmd == "nft list table inet halo":
            return self.nft_text
        if cmd.startswith("nft -j list set inet halo intent_mac"):
            return json.dumps({"nftables": [{"set": {"elem": [{"elem": {"val": "02:00:00:00:00:01", "expires": 42}}]}}]})
        return ""


@pytest.fixture
def fake_sh(monkeypatch):
    """replace halo.enforcer.sh (and every module that imported it by name) with a FakeKernel"""
    k = FakeKernel()
    import halo.enforcer as enf
    monkeypatch.setattr(enf, "sh", k)
    for name in ("halo.api", "halo.controller"):
        m = sys.modules.get(name)
        if m is not None and hasattr(m, "sh"):
            monkeypatch.setattr(m, "sh", k)
    return k
