#!/usr/bin/env python3
"""M4 - Intent / Override / Policy API (FastAPI). Runs in the gateway, bound to the LAN address only.
Auth uses bearer tokens from the environment. HALO_API_TOKENS (name:token,...) binds
lease owners to authenticated principals. With HALO_API_TOKEN alone, owner is a label."""
import functools, ipaddress, json, os, re, signal, sys, threading, time
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field
from halo import owner, policy
from halo.dashboard_metrics import DashboardMetrics
from halo.enforcer import LAN, STATE_DIR, WAN, Enforcer, check_safe, gate_open, lease_timeout, sh

app = FastAPI(title="HALO-Walk intent API", version="1.0")
enf, lim = Enforcer(), policy.Limits()
TOKEN = os.environ.get("HALO_API_TOKEN", "")
PRINCIPALS = {}
for binding in filter(None, os.environ.get("HALO_API_TOKENS", "").split(",")):
    name, sep, token = binding.partition(":")
    if not sep or not name or not token or token in PRINCIPALS:
        raise ValueError("invalid HALO_API_TOKENS binding")
    PRINCIPALS[token] = name

LEASES = os.path.join(STATE_DIR, "leases.json")
_LEASE_LOCK = threading.Lock()


def _lease_locked(fn):
    """one lease change at a time: check, kernel update and registry write must not interleave (sync routes run in a pool)"""
    @functools.wraps(fn)
    def run(*a, **kw):
        with _LEASE_LOCK:
            return fn(*a, **kw)
    return run
OVR = os.path.join(STATE_DIR, "overrides.json")
DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
dashboard_metrics = DashboardMetrics(STATE_DIR, os.environ.get("HALO_CTL_OUT", "/tmp/halo_ctl"), enf)
_UI = Path(__file__).with_name("dashboard.html").read_text(encoding="utf-8")


def auth(authorization: str = Header(default="")):
    if PRINCIPALS:
        if authorization.startswith("Bearer ") and authorization[7:] in PRINCIPALS:
            return PRINCIPALS[authorization[7:]]
    elif TOKEN and authorization == "Bearer " + TOKEN:
        return None
    raise HTTPException(401, "missing or invalid bearer token")


def load(p, d):
    try:
        return json.load(open(p))
    except Exception:
        return d


def save(p, o):
    os.makedirs(STATE_DIR, exist_ok=True)
    with open(p + ".tmp", "w") as f:
        json.dump(o, f)
    os.replace(p + ".tmp", p)


def device_addrs(ip):
    """MAC of the device and every IPv4/IPv6 address the gateway has learnt for that MAC (privacy addresses too)"""
    try:
        target = ipaddress.ip_address(ip)
    except ValueError:
        return None, []
    neighbors = {}
    for line in sh("ip neigh show dev %s" % LAN, check=False).splitlines():
        fields = line.split()
        if not fields or "lladdr" not in fields:
            continue
        try:
            addr = ipaddress.ip_address(fields[0])
            mac = fields[fields.index("lladdr") + 1].lower()
        except (ValueError, IndexError):
            continue
        neighbors[addr] = mac
    mac = neighbors.get(target)
    return mac, [str(addr) for addr, owner in neighbors.items()
                 if owner == mac and not (addr.version == 6 and addr.is_link_local)]


def _lease_registry():
    # An unreadable registry cannot establish ownership of any address.
    try:
        with open(LEASES) as f:
            return json.load(f)
    except FileNotFoundError:
        return []


def _require_owner(owner, principal):
    if principal is not None and owner != principal:
        raise HTTPException(403, "not_lease_owner")


def _lease_failure(reason, error, undo=None):
    reasons = [f"{reason}: {str(error)[:120]}"]
    if undo is not None:
        try:
            undo()
        except Exception as rollback_error:
            reasons.append(f"rollback_failed: {str(rollback_error)[:120]}")
    return JSONResponse({"admitted": False, "enforcing": False, "reasons": reasons}, status_code=503)


def _save_leases(leases, undo):
    try:
        save(LEASES, leases)
    except Exception as error:
        return _lease_failure("registry_write_failed", error, undo)


def _leased_ips(leases):
    return {str(ipaddress.ip_address(ip)) for lease in leases for ip in lease["ips"]}


def _restore_lease(lease, ips, replaced_ips=()):
    deadline = lease["expires_at"]
    mac = lease["lease_id"]
    # Confirmation bounds the kernel insertion time. Shorten a slow restore
    # before releasing the lease lock so its timeout fits the original grant.
    latency = 0.0
    installed = replaced_ips
    for _ in range(3):
        started = time.time()
        remaining = deadline - started - latency
        if remaining < 1:
            break
        enf.renew_lease(mac, ips, remaining, old_ips=installed)
        installed = ips
        confirmed = time.time()
        if confirmed + lease_timeout(remaining) <= deadline:
            return
        latency = max(latency, confirmed - started)
    enf.del_lease(mac, installed)
    if deadline - time.time() >= 1:
        raise RuntimeError("could not restore kernel lease within its original deadline")


_LEASE_TTL_DESCRIPTION = (
    "Requested seconds. The API reports expires_at as granted_at + ttl. "
    "The kernel element timeout is max(1, ttl - 1) seconds."
)


class Intent(BaseModel):
    device: str = Field(..., description="LAN IPv4/IPv6 address of the device to protect")
    cls: str = "call"
    ttl: int = Field(3600, description=_LEASE_TTL_DESCRIPTION)
    owner: str = "user"
    reason: str = ""


class IntentRenew(BaseModel):
    owner: str
    ttl: int = Field(description=_LEASE_TTL_DESCRIPTION)


class Override(BaseModel):
    device: str | None = None
    flow: list | None = Field(None, description="[proto, lan_ip, lan_port, wan_ip, wan_port]")
    cls: str
    ttl: int = 600


class Policy(BaseModel):
    rate_dl: float | None = None
    rate_ul: float | None = None
    autorate: int | None = None
    promote_p: float | None = None
    tin_mode: str | None = None
    note: str | None = None


HEALTH_MIN_S = 1.0                                   # unauthenticated route: at most one kernel check per second
_health_lock, _health_last = threading.Lock(), (None, 0.0)


def _may_check(key):
    global _health_last
    with _health_lock:
        now = time.monotonic()
        if key == _health_last[0] and now - _health_last[1] < HEALTH_MIN_S:
            return False
        _health_last = (key, now)
        return True


@app.get("/v1/health")
def health():
    """No kernel result is ever cached: success is reported only from a read-back made for this very request. A request
    arriving within HEALTH_MIN_S of the last check gets checked=false and null results (unknown, never success)."""
    path = os.path.join(STATE_DIR, "safe.json")
    hb = load(path, None)
    rec = owner.read()
    epoch = rec["epoch"] if rec else None
    if (isinstance(hb, dict) and "epoch" in hb and hb["epoch"] == epoch and
            all(type(hb.get(k)) in (int, float) for k in ("rate_dl", "rate_ul")) and
            isinstance(hb.get("errors"), list)):
        out = {k: hb.get(k) for k in ("t", "epoch", "rate_dl", "rate_ul")}       # error text is not published here
        out.update(checked=False, gate_closed=None, shapers_ok=None, verified=None)
        if _may_check((path, epoch, hb.get("t"))):
            result = check_safe(hb["rate_dl"], hb["rate_ul"])
            if owner.read() != rec or load(path, None) != hb:
                out = None
            else:
                out.update(checked=True, gate_closed=result["gate_closed"], shapers_ok=result["shapers_ok"],
                           verified=result["verified"] and hb.get("verified") is True)
        hb = out
    else:
        hb = None
    try:
        age = time.time() - os.path.getmtime(os.path.join(STATE_DIR, "heartbeat"))
    except OSError:
        age = None
    return {"controller_heartbeat_age_s": age, "safe_state": hb}


@app.post("/v1/intents", status_code=201)
@_lease_locked
def add_intent(i: Intent, principal: str | None = Depends(auth)):
    """Grant a lease and report the requested deadline, granted_at + ttl."""
    _require_owner(i.owner, principal)
    mac, ips = device_addrs(i.device)
    if not mac:
        return JSONResponse({"admitted": False, "reasons": ["device_not_found_on_lan"]}, status_code=404)
    now = time.time()
    active = [l for l in _lease_registry() if l["expires_at"] > now]
    cur = next((l for l in active if l["lease_id"] == mac), None)
    replacing = cur is not None and cur["owner"] == i.owner
    others = [l for l in active if l["lease_id"] != mac] if replacing else active
    v = policy.shield_lease(i.model_dump(), others, lim)
    if not v.ok:
        return JSONResponse({"admitted": False, "reasons": v.reasons}, status_code=409)
    if cur is not None and not replacing:
        return JSONResponse({"admitted": False, "reasons": ["device_already_leased"]}, status_code=409)
    taken = _leased_ips(others)
    if taken.intersection(ips):
        return JSONResponse({"admitted": False, "reasons": ["device_already_leased"]}, status_code=409)
    try:
        if cur is None:
            enf.add_lease(mac, ips, i.ttl)
            undo = lambda: enf.del_lease(mac, ips)
        else:
            old_ips = sorted(_leased_ips([cur]) - taken)
            enf.renew_lease(mac, ips, i.ttl, old_ips=old_ips)
            undo = lambda: _restore_lease(cur, old_ips, ips)
    except Exception as error:
        return _lease_failure("enforcement_failed", error)
    granted_at = time.time()
    lease = {"lease_id": mac, "device": i.device, "ips": ips, "cls": i.cls, "owner": i.owner, "reason": i.reason,
             "granted_at": granted_at, "expires_at": granted_at + i.ttl}
    return _save_leases(others + [lease], undo) or {"admitted": True, "enforcing": gate_open(), **lease}


@app.put("/v1/intents/{lease_id}")
@_lease_locked
def renew_intent(lease_id: str, r: IntentRenew, principal: str | None = Depends(auth)):
    """Renew a lease and report the requested deadline, granted_at + ttl."""
    _require_owner(r.owner, principal)
    now = time.time()
    active = [l for l in _lease_registry() if l["expires_at"] > now]
    cur = next((l for l in active if l["lease_id"] == lease_id), None)
    if cur is None:
        return JSONResponse({"admitted": False, "reasons": ["lease_not_found"]}, status_code=404)
    _require_owner(cur["owner"], principal)
    if cur["owner"] != r.owner:
        return JSONResponse({"admitted": False, "reasons": ["not_lease_owner"]}, status_code=409)
    others = [l for l in active if l["lease_id"] != lease_id]
    v = policy.shield_lease({"device": cur["device"], "cls": cur["cls"], "ttl": r.ttl, "owner": r.owner}, others, lim)
    if not v.ok:
        return JSONResponse({"admitted": False, "reasons": v.reasons}, status_code=409)
    mac, ips = device_addrs(cur["device"])              # privacy addresses rotate: renew what the device has now
    if mac != lease_id:
        return JSONResponse({"admitted": False, "reasons": ["device_not_found_on_lan"]}, status_code=404)
    taken = _leased_ips(others)
    if taken.intersection(ips):
        return JSONResponse({"admitted": False, "reasons": ["device_already_leased"]}, status_code=409)
    old_ips = sorted(_leased_ips([cur]) - taken)
    try:
        enf.renew_lease(lease_id, ips, r.ttl, old_ips=old_ips)
    except Exception as error:
        return _lease_failure("enforcement_failed", error)
    granted_at = time.time()
    lease = {**cur, "ips": ips, "granted_at": granted_at, "expires_at": granted_at + r.ttl}
    undo = lambda: _restore_lease(cur, old_ips, ips)
    return _save_leases(others + [lease], undo) or {"admitted": True, "enforcing": gate_open(), **lease}


@app.get("/v1/intents", dependencies=[Depends(auth)])
@_lease_locked
def list_intents():
    return {"kernel": enf.leases(), "registry": [l for l in _lease_registry() if l["expires_at"] > time.time()]}


@app.delete("/v1/intents/{lease_id}")
@_lease_locked
def del_intent(lease_id: str, principal: str | None = Depends(auth)):
    leases = _lease_registry()
    now = time.time()
    matching = [l for l in leases if l["lease_id"] == lease_id]
    if not matching:
        return {"revoked": lease_id}
    cur = next((l for l in matching if l["expires_at"] > now), matching[0])
    _require_owner(cur["owner"], principal)
    others = [l for l in leases if l["lease_id"] != lease_id]
    if cur["expires_at"] <= now:
        return _save_leases(others, None) or {"revoked": lease_id}
    ips = sorted(_leased_ips([cur]) - _leased_ips(l for l in others if l["expires_at"] > now))
    undo = lambda: _restore_lease(cur, ips, ips)
    try:
        enf.del_lease(lease_id, ips)
    except Exception as error:
        return _lease_failure("enforcement_failed", error, undo)
    return _save_leases(others, undo) or {"revoked": lease_id}


def poke_controller():
    """SIGUSR1 -> the controller's slow loop classifies now (it picks up overrides.json) instead of at its next 1 s tick.
    Only a live process whose cmdline is the controller is signalled (a stale pid file must never hit another process)."""
    try:
        pid = int(open(os.path.join(STATE_DIR, "ctl.pid")).read())
        if b"halo.controller" in open("/proc/%d/cmdline" % pid, "rb").read():
            os.kill(pid, signal.SIGUSR1)
    except (OSError, ValueError):
        pass


def write_label(o):
    os.makedirs(DATA, exist_ok=True)
    with open(os.path.join(DATA, "override_labels.jsonl"), "a") as f:
        f.write(json.dumps({"t": time.time(), **o.model_dump()}) + "\n")


def _override_addr(value):
    addr = ipaddress.ip_address(value)
    if getattr(addr, "scope_id", None) is not None:
        raise ValueError("expected an unscoped address")
    return addr


@app.post("/v1/overrides", dependencies=[Depends(auth)])
def override(o: Override, bg: BackgroundTasks):
    """correction of a misclassification: the nft mark is written SYNCHRONOUSLY in the request (one in-process
    libnftables transaction, no exec) and the call returns; the registry write, the controller wake-up (SIGUSR1) and the
    training label happen after the data plane is already correct. Expiry is the kernel's (element timeout) + TTL."""
    if o.cls not in policy.TIN:
        raise HTTPException(422, "cls must be one of %s" % list(policy.TIN))
    t_rx = time.time()
    tin, until = policy.TIN[o.cls], t_rx + o.ttl
    if o.flow:
        try:
            proto, lip, lport, wip, wport = o.flow
            lip, wip = _override_addr(lip), _override_addr(wip)
            lport, wport = int(lport), int(wport)
            if (not isinstance(proto, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", proto)
                    or lip.version != wip.version or not (0 <= lport <= 65535 and 0 <= wport <= 65535)):
                raise ValueError("invalid flow tuple")
        except (TypeError, ValueError, OverflowError):
            raise HTTPException(422, "invalid flow tuple")
        key = (proto, str(lip), lport, str(wip), wport)
        # replace-in-place in ONE atomic transaction (destroy = delete-if-present)
        enf.nft_batch([Enforcer.flow_destroy(key), Enforcer.flow_element(key, tin, o.ttl)])
        name = "|".join(map(str, key))
    elif o.device:
        try:
            name = str(_override_addr(o.device))
        except ValueError:
            raise HTTPException(422, "invalid device address")
        enf.override_device(name, tin, o.ttl)
    else:
        raise HTTPException(422, "device or flow required")
    t_applied = time.time()
    ov = load(OVR, {})
    ov[name] = {"cls": o.cls, "until": until}
    save(OVR, ov)
    poke_controller()
    bg.add_task(write_label, o)
    return {"applied": True, "enforcing": gate_open(), "tin": policy.TIN_NAME[tin], "expires_at": until, "t_rx": t_rx, "apply_latency_s": round(t_applied - t_rx, 3)}


@app.get("/v1/flows", dependencies=[Depends(auth)])
def flows():
    return load(os.path.join(STATE_DIR, "flows.json"), {"flows": []})


@app.post("/v1/policy", status_code=202, dependencies=[Depends(auth)])
def push_policy(p: Policy):
    req = {k: v for k, v in p.model_dump().items() if v is not None}
    v = policy.shield_policy(req, lim)
    if not v.ok:
        return JSONResponse({"accepted": False, "reasons": v.reasons}, status_code=409)
    save(os.path.join(STATE_DIR, "txn_request.json"), req)
    return {"accepted": True, "transaction": "prepare -> shadow-check -> apply -> read-back -> health window -> commit|rollback"}


@app.get("/v1/state", dependencies=[Depends(auth)])
def state():
    return {"rate_dl": enf.read_rate(LAN), "rate_ul": enf.read_rate(WAN), "lkg": load(os.path.join(STATE_DIR, "lkg.json"), {}).get("hash"),
            "heartbeat": open(os.path.join(STATE_DIR, "heartbeat")).read() if os.path.exists(os.path.join(STATE_DIR, "heartbeat")) else None}


@app.get("/metrics", response_class=PlainTextResponse)
def metrics():
    """Prometheus exposition: shaper rate and CAKE per-tin counters (queue depth, drops, delay)"""
    out = []
    for name, dev in (("download", LAN), ("upload", WAN)):
        q = enf.tin_stats(dev)
        if not q:
            continue
        out.append('halo_shaper_rate_mbit{dir="%s"} %.3f' % (name, q["options"]["bandwidth"] * 8 / 1e6))
        for t, tn in zip(q.get("tins", []), ("bulk", "best_effort", "video", "voice")):
            for k in ("sent_bytes", "backlog_bytes", "drops", "ecn_mark", "peak_delay_us", "avg_delay_us"):
                out.append('halo_tin_%s{dir="%s",tin="%s"} %s' % (k, name, tn, t.get(k, 0)))
    return "\n".join(out) + "\n"


@app.get("/ui", response_class=HTMLResponse)
def dashboard():
    return HTMLResponse(_UI, headers={
        "Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                                   "connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'",
    })


@app.get("/v1/metrics", dependencies=[Depends(auth)])
def dashboard_data():
    return JSONResponse(dashboard_metrics.snapshot(), headers={
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
    })


def warm_up():
    """first-request costs (pydantic validation, auth, JSON, the nft library, the threadpool) are paid at start-up,
    not by the first user request: on the emulated gateway they were ~1 s of the first override."""
    try:
        enf.nft_batch([])
        from halo.enforcer import NFT, _fast_ok
        if _fast_ok():
            NFT.available()
        o = Override(device="10.0.0.254", cls="call", ttl=1)
        o.model_dump()
        json.dumps({"a": 1})
    except Exception:
        pass


if __name__ == "__main__":
    import uvicorn
    warm_up()
    # NOT niced (deliberate, see docs/PRIORITY_SCHEME.md): the intent API is idle almost always, but user requests
    # (override/lease) must be served promptly; latency comes from the synchronous in-process nft write, not priority
    uvicorn.run(app, host=os.environ.get("HALO_API_BIND", "10.0.0.1"), port=8080, log_level="warning")
