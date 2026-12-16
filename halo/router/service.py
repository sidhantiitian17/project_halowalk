"""The procd service: `python3 -m halo.router.service` (started by /etc/init.d/halo).

Always runs the dashboard/API. Runs the QoS engine only when `uci get halo.main.enabled` is 1. Order on enable:
doctor -> snapshot (flash) -> switch off conflicting features -> engine. On disable, stop, a crash of the engine or
SIGTERM: stop engine -> restore -> verify. A snapshot found at start means the last run did not finish cleanly: it is
restored before anything else. Two engine failures in a row switch Halo off (enabled=0) so a bad state cannot loop.
"""
import json, os, secrets, signal, subprocess, sys, time

from halo.router import netstate, platform
from halo.router.platform import sh, uci_get

RUN = os.environ.get("HALO_ROUTER_RUN", "/var/run/halo")
STATE, CTL, OUT = os.path.join(RUN, "state"), os.path.join(RUN, "ctl"), os.path.join(RUN, "out")
STATUS = os.path.join(RUN, "status.json")
TOKEN_FILE = os.path.join(netstate.ETC, "token")
PY = sys.executable or "python3"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MAX_FAILURES = 2


def log(msg, **kw):
    line = " ".join([msg] + ["%s=%s" % kv for kv in kw.items()])
    sh(["logger", "-t", "halo", line])
    print(line, flush=True)


def config():
    def num(key, default, lo, hi):
        try:
            v = int(float(uci_get("halo.main.%s" % key, default)))
        except (TypeError, ValueError):
            v = default
        return min(hi, max(lo, v))
    mode = uci_get("halo.main.mode", "halo")
    clf = uci_get("halo.main.classifier", "heur")
    return {"enabled": uci_get("halo.main.enabled", "0") == "1", "mode": mode if mode in ("halo", "static") else "halo",
            "plan_dl": num("plan_dl", 100, 1, 1000), "plan_ul": num("plan_ul", 20, 1, 1000),
            "failures": num("failures", 0, 0, 99), "classifier": clf if clf in ("heur", "ml", "hybrid") else "heur",
            "api_port": num("api_port", 8080, 1, 65535)}


def uci_set(**kv):
    for k, v in kv.items():
        sh(["uci", "set", "halo.main.%s=%s" % (k, v)])
    sh(["uci", "commit", "halo"])


def router_token():
    try:
        with open(TOKEN_FILE) as f:
            tok = f.read().strip()
            if len(tok) >= 32:
                return tok
    except OSError:
        pass
    tok = secrets.token_urlsafe(32)
    os.makedirs(netstate.ETC, mode=0o700, exist_ok=True)
    fd = os.open(TOKEN_FILE + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(tok)
    os.replace(TOKEN_FILE + ".tmp", TOKEN_FILE)
    return tok


class Service:
    def __init__(self):
        self.api = self.engine = self.watchdog = None
        self.running = None          # config the engine was started with
        self.stop = False
        self.last_error = None
        for d in (RUN, STATE, CTL, OUT):
            os.makedirs(d, mode=0o700, exist_ok=True)

    # ------------------------------------------------------------ environment
    def env(self, cfg, lan=None, wan=None):
        lan, wan = lan or platform.lan_device(), wan or platform.wan_device()
        tok = router_token()
        e = dict(os.environ, PYTHONPATH=ROOT, HALO_STATE=STATE, HALO_GATEWAY_CTL=CTL,
                 HALO_API_TOKENS="router:%s" % tok, HALO_API_ADMINS="router", HALO_ENVIRONMENT="live",
                 HALO_API_PORT=str(cfg["api_port"]), HALO_API_BIND="0.0.0.0", HALO_ROUTER="1",
                 HALO_SITE_DIR=os.environ.get("HALO_SITE_DIR", os.path.join(ROOT, "site")))
        e.pop("HALO_API_TOKEN", None)
        if lan and wan:
            e.update(HALO_LAN=lan, HALO_WAN=wan, HALO_LAN_CIDRS=" ".join(platform.lan_cidrs()))
        if self.running:
            e.update(HALO_GATEWAY_MODE_NOW=self.running["mode"], HALO_GATEWAY_RATE_NOW=str(self.running["plan_dl"]),
                     HALO_RTT_PROBES="on" if self.running["mode"] == "halo" else "off")
        return e

    def write_status(self, cfg):
        st = {"enabled": cfg["enabled"], "running": bool(self.running), "mode": cfg["mode"], "plan_dl": cfg["plan_dl"],
              "plan_ul": cfg["plan_ul"], "failures": cfg["failures"], "last_error": self.last_error,
              "snapshot": netstate.load_snapshot() is not None, "t": time.time()}
        tmp = STATUS + ".tmp"
        with open(tmp, "w") as f:
            json.dump(st, f)
        os.replace(tmp, STATUS)

    # ------------------------------------------------------------ processes
    def _spawn(self, args, env, name):
        logf = open(os.path.join(OUT, name + ".log"), "ab")
        return subprocess.Popen([PY, *args], env=env, stdout=logf, stderr=subprocess.STDOUT, cwd=ROOT)

    @staticmethod
    def _kill(p, grace=8.0):
        if p is None or p.poll() is not None:
            return
        p.terminate()
        try:
            p.wait(grace)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()

    def restart_api(self, cfg):
        self._kill(self.api, 3)
        self.api = self._spawn(["-m", "halo.router.web"], self.env(cfg), "api")
        self._api_started = time.time()

    def start_engine(self, cfg):
        lan, wan = platform.lan_device(), platform.wan_device()
        doc = platform.doctor()
        if doc["verdict"] != "READY":
            bad = [c["id"] + ": " + c["detail"] for c in doc["checks"] if not c["ok"] and c["severity"] != "warning"]
            raise RuntimeError("router not ready: " + "; ".join(bad))
        snap = netstate.snapshot(lan, wan)
        netstate.apply_conflicts(snap)
        sh(["sysctl", "-qw", "%s=1" % netstate.ACCT])
        env = self.env(cfg, lan, wan)
        dl, ul = cfg["plan_dl"], cfg["plan_ul"]
        if cfg["mode"] == "static":
            from halo.enforcer import Enforcer, cake_cmd
            for dev, rate, opts in ((lan, dl, Enforcer.DL_OPTS), (wan, ul, Enforcer.UL_OPTS)):
                sh(cake_cmd(dev, "replace", rate, opts.replace(" fwmark 0x0f", "")).split(), check=True)
            self.engine = None
        else:
            from halo.router import engine
            marker, handle = engine.create_marking_table(lan, wan)
            safe = (str(0.4 * dl), str(0.4 * ul))
            from halo.rtt_probe import DEFAULT_HOSTS
            self.engine = self._spawn(
                ["-m", "halo.router.engine", marker, str(handle), "--plan-dl", str(dl), "--plan-ul", str(ul),
                 "--safe-dl", safe[0], "--safe-ul", safe[1], "--classifier", cfg["classifier"],
                 "--model", os.path.join(ROOT, "halo", "model.json"), "--out", os.path.join(OUT, "controller"),
                 "--reflectors", "--rtt-reflectors", *DEFAULT_HOSTS, "--sentinel", "0"], env, "controller")
            self.watchdog = self._spawn(["-m", "halo.watchdog", "2.0", *safe], env, "watchdog")
        self.running = dict(cfg)
        log("enabled", mode=cfg["mode"], plan_dl=dl, plan_ul=ul, lan=lan, wan=wan)

    def stop_engine(self, reason):
        self._kill(self.watchdog)
        self._kill(self.engine)
        self.engine = self.watchdog = None
        was = self.running is not None
        self.running = None
        problems = netstate.restore()
        if problems:
            self.last_error = "restore incomplete: " + "; ".join(problems)
            log("restore_failed", reason=reason, problems=self.last_error)
        elif was:
            log("disabled", reason=reason, note="network restored and verified")
        return problems

    # ------------------------------------------------------------ control files written by the dashboard API
    def read_ctl(self, cfg):
        changed = False
        for name in ("rate", "mode", "stop"):
            p = os.path.join(CTL, name)
            if not os.path.exists(p):
                continue
            try:
                with open(p) as f:
                    val = f.read().strip()
            finally:
                os.unlink(p)
            if name == "rate" and val.isdigit() and 1 <= int(val) <= 1000:
                ul = max(1, round(int(val) * cfg["plan_ul"] / max(1, cfg["plan_dl"])))
                uci_set(plan_dl=int(val), plan_ul=ul)
                changed = True
            elif name == "mode" and val in ("halo", "static"):
                uci_set(mode=val)
                changed = True
            elif name == "stop":
                uci_set(enabled=0)
                changed = True
        return changed

    # ------------------------------------------------------------ main loop
    def step(self):
        cfg = config()
        if self.read_ctl(cfg):
            cfg = config()
        if self.api is None or self.api.poll() is not None:
            now = time.time()
            crashed_fast = self.api is not None and now - getattr(self, "_api_started", 0) < 30
            self._api_backoff = min(60, max(2, 2 * getattr(self, "_api_backoff", 1))) if crashed_fast else 0
            if now >= getattr(self, "_api_started", 0) + self._api_backoff:
                self.restart_api(cfg)
        want = cfg["enabled"] and cfg["failures"] < MAX_FAILURES
        if self.running and (not want or any(self.running[k] != cfg[k] for k in ("mode", "plan_dl", "plan_ul", "classifier"))):
            self.stop_engine("config changed" if want else "disabled")
            self.restart_api(cfg)
        if self.engine is not None and self.engine.poll() is not None:
            self.last_error = "controller exited with code %s" % self.engine.returncode
            self.stop_engine("controller exited")
            cfg["failures"] += 1
            uci_set(failures=cfg["failures"], **({"enabled": 0} if cfg["failures"] >= MAX_FAILURES else {}))
            self.restart_api(cfg)
            want = False
        if want and not self.running:
            try:
                self.start_engine(cfg)
                self.last_error = None
                self.restart_api(cfg)
            except Exception as error:      # any failure while enabling: undo and count it
                self.last_error = str(error)[:300]
                log("enable_failed", error=self.last_error)
                self.stop_engine("enable failed")
                uci_set(failures=cfg["failures"] + 1)
        elif self.running and self.engine is not None and cfg["failures"]:
            started = getattr(self, "_healthy_since", None) or time.time()
            self._healthy_since = started
            if time.time() - started > 120:
                uci_set(failures=0)
                self._healthy_since = None
        self.write_status(config())

    @staticmethod
    def ensure_dns():
        """`halo.lan` -> the router's LAN address (dnsmasq host entry, kept in step when the LAN address changes)"""
        ip = platform.lan_address()
        if not ip or uci_get("dhcp.halo_lan.ip") == ip:
            return
        sh(["uci", "set", "dhcp.halo_lan=domain"])
        sh(["uci", "set", "dhcp.halo_lan.name=halo"])
        sh(["uci", "set", "dhcp.halo_lan.ip=%s" % ip])
        sh(["uci", "commit", "dhcp"])
        sh(["/etc/init.d/dnsmasq", "reload"])

    def run(self):
        try:
            self.ensure_dns()
        except Exception as error:
            log("dns_entry_failed", error=str(error)[:200])
        signal.signal(signal.SIGTERM, lambda *a: setattr(self, "stop", True))
        signal.signal(signal.SIGINT, lambda *a: setattr(self, "stop", True))
        if netstate.load_snapshot() is not None:
            log("recovering", note="previous run did not finish cleanly; restoring the network first")
            self.stop_engine("recovery")
        while not self.stop:
            try:
                self.step()
            except Exception as error:
                self.last_error = "service: %s" % str(error)[:200]
                log("service_error", error=self.last_error)
            time.sleep(1.0)
        self.stop_engine("service stopped")
        self._kill(self.api, 3)


def main():
    Service().run()


if __name__ == "__main__":
    main()
