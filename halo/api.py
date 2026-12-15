#!/usr/bin/env python3
"""M4 - Intent / Override / Policy API (FastAPI). Runs in the gateway, bound to the LAN address only.
Auth uses bearer tokens from the environment. HALO_API_TOKENS (name:token,...) binds
lease owners to authenticated principals. HALO_API_ADMINS lists privileged principal
names. With HALO_API_TOKEN alone, owner is a label."""
import functools, hmac, ipaddress, json, os, re, signal, socket, sys, tempfile, threading, time, zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, StreamingResponse
from pydantic import BaseModel, Field, StrictInt
from halo import intent_log, owner, policy
from halo.dashboard_metrics import DashboardMetrics, recovery_status
from halo.experiment_status import rig_status
from halo.enforcer import (
    KERNEL_ERRORS, LAN, LEASE_UDP_DL, LEASE_UDP_UL, STATE_DIR, WAN, Enforcer, check_safe, gate_open, gate_status,
    grant_lock, lease_timeout, override_timeout, sh,
)

app = FastAPI(title="HALO-Walk intent API", version="1.0")
enf, lim = Enforcer(), policy.Limits()
TOKEN = os.environ.get("HALO_API_TOKEN", "")
PRINCIPALS = {}
for binding in filter(None, os.environ.get("HALO_API_TOKENS", "").split(",")):
    name, sep, token = binding.partition(":")
    if not sep or not name or not token or token in PRINCIPALS:
        raise ValueError("invalid HALO_API_TOKENS binding")
    PRINCIPALS[token] = name
ADMINS = set(os.environ.get("HALO_API_ADMINS", "").split(",")) - {""}
ADMIN_TOKEN = os.environ.get("HALO_API_ADMIN_TOKEN", "")
if ADMIN_TOKEN and (ADMIN_TOKEN == TOKEN or ADMIN_TOKEN in PRINCIPALS):
    raise ValueError("HALO_API_ADMIN_TOKEN must be a separate credential")

LEASES = os.path.join(STATE_DIR, "leases.json")
OVR = os.path.join(STATE_DIR, "overrides.json")
_GRANT_LOCK = threading.Lock()
_override_renewals = {}


def _grant_locked(fn):
    """Serialize admission, kernel updates and registry writes across leases and overrides."""
    @functools.wraps(fn)
    def run(*a, **kw):
        with _GRANT_LOCK, grant_lock(STATE_DIR):
            return fn(*a, **kw)
    return run


DATA = os.environ.get("HALO_DATA_DIR") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
CTL_OUT = os.environ.get("HALO_CTL_OUT", "/tmp/halo_ctl")
AUTO_COOLDOWN_S = float(os.environ.get("HALO_AUTO_COOLDOWN_S", "1800"))      # user stop/cancel pauses auto leases on that device
AUTO_CEILING_S = float(os.environ.get("HALO_AUTO_CEILING_S", "1800"))        # auto-lease seconds per device per rolling hour
AUTO_PRINCIPALS = set(os.environ.get("HALO_AUTO_PRINCIPALS", "auto").split(",")) - {""}   # named principals that are the detector
MAC_RE = re.compile(r"^[0-9a-f]{2}(:[0-9a-f]{2}){5}$")
dashboard_metrics = DashboardMetrics(STATE_DIR, CTL_OUT, enf)
# The dashboard is a static bundle built from ui/ (npm run build:router). It is optional: the API never depends on it.
UI_DIR = Path(os.environ.get("HALO_UI_DIR", Path(__file__).with_name("ui_dist"))).resolve()
UI_CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; "
          "connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'")
# The explainer site (npm run build:site, kept outside the repository) is served at / when it has been built, so the
# story pages and the live dashboard share one address. Its policy also allows the videos and 3D models it shows.
SITE_DIR = Path(os.environ.get("HALO_SITE_DIR", Path(__file__).resolve().parent.parent.parent / "halowalk-site")).resolve()
SITE_CSP = ("default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
            "media-src 'self'; font-src 'self'; connect-src 'self' blob: data:; worker-src 'self' blob:; form-action 'none'; "
            "base-uri 'none'; frame-ancestors 'none'")
SITE_TYPES = {".mp4": "video/mp4", ".webm": "video/webm", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
              ".glb": "model/gltf-binary", ".ico": "image/x-icon", ".txt": "text/plain; charset=utf-8"}
UI_TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
            ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".woff2": "font/woff2", ".json": "application/json"}


def auth(authorization: str = Header(default="")):
    if PRINCIPALS:
        if authorization.startswith("Bearer ") and authorization[7:] in PRINCIPALS:
            return PRINCIPALS[authorization[7:]]
    elif TOKEN and authorization == "Bearer " + TOKEN:
        return None
    raise HTTPException(401, "missing or invalid bearer token")


def _named_admin(authorization, principal):
    return principal in ADMINS and not (TOKEN and authorization == "Bearer " + TOKEN)


def can_administer(authorization: str = Header(default=""), principal: str | None = Depends(auth)):
    return _named_admin(authorization, principal)


def _same_host(request: Request) -> bool:
    """True only for a browser on the gateway machine itself: the peer address equals the address the request
    arrived on (or is loopback), and the Host header names that address. The Host check blocks DNS rebinding,
    and the API sends no CORS headers, so other web origins cannot read the response."""
    client = request.client.host if request.client else ""
    server = (request.scope.get("server") or ("", 0))[0] or ""
    try:
        peer = ipaddress.ip_address(client)
    except ValueError:
        return False
    if not (peer.is_loopback or client == server):
        return False
    host = request.headers.get("host", "")
    host = host[1:host.index("]")] if host.startswith("[") and "]" in host else host.rsplit(":", 1)[0]
    return host in {"localhost", "127.0.0.1", "::1", server}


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


def device_addrs(ip, *, check=False):
    """MAC of the device and every IPv4/IPv6 address the gateway has learnt for that MAC (privacy addresses too)"""
    try:
        target = ipaddress.ip_address(ip)
    except ValueError:
        return None, []
    neighbors = {}
    for line in sh("ip neigh show dev %s" % LAN, check=check).splitlines():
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
    return mac, [str(addr) for addr, owner in neighbors.items() if owner == mac]


def _read_registry(path, empty):
    # An unreadable registry cannot establish ownership or available quota.
    try:
        with open(path) as f:
            return json.load(f)
    except FileNotFoundError:
        return empty


def _lease_registry():
    return _read_registry(LEASES, [])


def _active_overrides(now):
    return {key: record for key, record in _read_registry(OVR, {}).items() if record["until"] > now}


def _priority_overrides(active):
    return [o for o in active.values() if o["cls"] in policy.PRIORITY_OVERRIDES]


def _priority_budget(count):
    rates = {"dl": enf.read_rate(LAN), "ul": enf.read_rate(WAN)}
    per_grant = {"dl": LEASE_UDP_DL * 8 / 1000, "ul": LEASE_UDP_UL * 8 / 1000}
    return policy.priority_budget(count, rates, per_grant, lim)


def _scope_address(key):
    return key.split("|")[1] if "|" in key else key.lower()


def _foreign_override(active, name, device_keys, principal):
    if principal is None:
        return False
    device = name is None or "|" not in name
    return any(
        record.get("owner") != principal and (
            key == name or ((device or "|" not in key) and _scope_address(key) in device_keys)
        )
        for key, record in active.items()
    )


def _retire_lease_overrides(lease, deadline=0, addrs=()):
    """Remove grants that a revocation or a narrower renewal would invalidate."""
    records = _read_registry(OVR, {})
    retired = {key for key, record in records.items()
               if record.get("lease_id") == lease["lease_id"] and record.get("owner") == lease["owner"]
               and (record["until"] > deadline or _scope_address(key) not in addrs)}
    if not retired:
        return
    lines = []
    for key in sorted(retired):
        if "|" in key:
            proto, lip, lport, wip, wport = key.split("|")
            lines.append(Enforcer.flow_destroy((proto, lip, int(lport), wip, int(wport))))
        else:
            lines.append(Enforcer.device_destroy(key))
            lines.extend(enf.device_flow_destroys(key))
    save(OVR, {key: record for key, record in records.items() if key not in retired})
    try:
        enf.nft_batch(lines)
    except Exception:
        save(OVR, records)
        raise
    poke_controller()


def _save_changed_lease(leases, undo, cur, new=None, addrs=()):
    try:
        _retire_lease_overrides(cur, new["expires_at"] if new else 0, addrs)
    except Exception as error:
        return _lease_failure("override_cleanup_failed", error, undo)
    return _save_leases(leases, undo)


def _lease_reasons(req, leases, active_overrides, principal):
    overrides = _priority_overrides(active_overrides)
    if principal is None:
        # Any override by the shared bearer counts against this caller's lease owner label.
        overrides = [{**o, "owner": req["owner"]} for o in overrides]
    active = leases + overrides
    reasons = policy.shield_lease(req, active, lim).reasons
    if not reasons and principal is not None and overrides:
        reasons = _priority_budget(len(active) + 1)
    return reasons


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


def _lease_enforcement_ips(addrs):
    ips = (ipaddress.ip_address(addr) for addr in addrs)
    return [str(ip) for ip in ips if not (ip.version == 6 and ip.is_link_local)]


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
    # Under 1 s was left: the original grant cannot be reinstalled, so it is removed (fail closed)
    # and the caller must hear that the previous lease was not restored.
    raise RuntimeError("original lease had under 1 s left; removed instead of restored")


_LEASE_TTL_DESCRIPTION = (
    "Requested seconds. The API reports expires_at as granted_at + ttl. "
    "The kernel element timeout is max(1, ttl - 1) seconds."
)


Source = Literal["ui", "auto", "laya", "api"]


class Intent(BaseModel):
    device: str = Field(..., description="LAN IPv4/IPv6 address of the device to protect")
    cls: str = "call"
    ttl: int = Field(3600, description=_LEASE_TTL_DESCRIPTION)
    owner: str = "user"
    reason: str = ""
    source: Source = Field("api", description="Who asked: ui, auto (detector), laya (natural language) or api")


class IntentRenew(BaseModel):
    owner: str
    ttl: int = Field(description=_LEASE_TTL_DESCRIPTION)
    source: Source | None = None
    reason: str | None = None


class IntentAdjust(BaseModel):
    owner: str
    delta_s: int | None = Field(None, description="Seconds to add to (or, negative, remove from) the time left")
    remaining_s: int | None = Field(None, description="Set the time left to exactly this many seconds")
    source: Source = "api"
    reason: str = ""


class Label(BaseModel):
    label: str


class Override(BaseModel):
    device: str | None = None
    flow: list | None = Field(None, description="[proto, lan_ip, lan_port, wan_ip, wan_port]")
    cls: str
    ttl: int = Field(600, ge=1, le=lim.max_lease_ttl)
    source: Source = "api"
    reason: str = ""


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


# ---- intent layer: sources, user suppression of auto leases, auto-lease time ceiling -------------------------------
def _state_file(name):
    return os.path.join(STATE_DIR, name)


def _labels():
    labels = load(os.path.join(DATA, "device_labels.json"), {})
    return labels if isinstance(labels, dict) else {}


def _note(event, **fields):
    """Intent activity goes to events.jsonl; a failed write never blocks enforcement."""
    intent_log.log_event(CTL_OUT, event, **fields)


def _suppressed_until(mac, now):
    records = load(_state_file("suppress.json"), {})
    until = records.get(mac) if isinstance(records, dict) else None
    return until if isinstance(until, (int, float)) and until > now else None


def _suppress(mac, now):
    records = load(_state_file("suppress.json"), {})
    records = {k: v for k, v in (records.items() if isinstance(records, dict) else ())
               if isinstance(v, (int, float)) and v > now}
    until = now + AUTO_COOLDOWN_S
    records[mac] = until
    save(_state_file("suppress.json"), records)
    return until


def _auto_reasons(mac, ttl, now):
    """Extra admission rules that apply only to automatic leases (user cooldown and hourly time ceiling)."""
    reasons = []
    until = _suppressed_until(mac, now)
    if until is not None:
        reasons.append("auto_suppressed_by_user(until=%d)" % until)
    ledger = load(_state_file("auto_ledger.json"), {}).get(mac, [])
    if intent_log.ledger_used(ledger, now) + intent_log.ledger_extra(ledger, now, now + ttl, now) > AUTO_CEILING_S:
        reasons.append("auto_hourly_ceiling(%ds)" % AUTO_CEILING_S)
    return reasons


def _ledger_add(mac, start, end, now):
    ledger = load(_state_file("auto_ledger.json"), {})
    ledger = {k: intent_log.ledger_prune(v, now) for k, v in ledger.items()}
    ledger[mac] = intent_log.ledger_prune(ledger.get(mac, []) + [[start, end]], now)
    save(_state_file("auto_ledger.json"), {k: v for k, v in ledger.items() if v})


def _is_auto(principal, declared):
    """Auto limits follow the authenticated principal. With only the shared bearer there is no identity to check,
    so the declared source is all there is (documented limitation)."""
    return principal in AUTO_PRINCIPALS if PRINCIPALS else declared == "auto"


def _check_source(principal, declared):
    if PRINCIPALS and declared == "auto" and principal not in AUTO_PRINCIPALS:
        raise HTTPException(403, "auto_source_requires_auto_principal")


def _bad_ttl():
    return JSONResponse({"admitted": False, "reasons": ["ttl_invalid(1..%d)" % lim.max_lease_ttl]}, status_code=422)


def _plain(result):
    """Attach plain-word reasons to a rejection body (codes stay as they are)."""
    if isinstance(result, JSONResponse):
        body = json.loads(result.body)
        if body.get("reasons"):
            body["reasons_plain"] = intent_log.plain_reasons(body["reasons"])
            return JSONResponse(body, status_code=result.status_code)
    return result


def _logged(result, ctx, event):
    """Record the outcome of an intent request and return it (with plain-word reasons when rejected)."""
    mac = ctx.get("mac")
    base = {"source": ctx.get("source"), "device": ctx.get("device"), "mac": mac,
            "label": _labels().get(mac) if mac else None, "cls": ctx.get("cls"), "owner": ctx.get("owner"),
            "reason": (ctx.get("reason") or "")[:200], "ttl": ctx.get("ttl")}
    if isinstance(result, JSONResponse):
        result = _plain(result)
        _note("reject", **base, status=result.status_code, reasons=json.loads(result.body).get("reasons", []))
    elif isinstance(result, dict) and result.get("admitted"):
        _note(event, **base, granted_at=result["granted_at"], expires_at=result["expires_at"],
              remaining_s=round(result["expires_at"] - result["granted_at"]), lease_source=result.get("source"))
    return result


def _clip(text):
    return (text or "")[:200]


def _add_intent(i, principal, ctx):
    auto = _is_auto(principal, i.source)
    if auto:
        i = i.model_copy(update={"source": "auto"})          # the detector's requests are always recorded and limited as auto
    ctx.update(source=i.source, device=i.device, cls=i.cls, owner=i.owner, reason=i.reason, ttl=i.ttl)
    if i.source != "api" and not 1 <= i.ttl <= lim.max_lease_ttl:
        return _bad_ttl()
    mac, addrs = device_addrs(i.device)
    if not mac:
        return JSONResponse({"admitted": False, "reasons": ["device_not_found_on_lan"]}, status_code=404)
    ctx["mac"] = mac
    now = time.time()
    active = [l for l in _lease_registry() if l["expires_at"] > now]
    cur = next((l for l in active if l["lease_id"] == mac), None)
    replacing = cur is not None and cur["owner"] == i.owner
    ctx["event"] = "renew" if replacing else "admit"
    others = [l for l in active if l["lease_id"] != mac] if replacing else active
    overrides = _active_overrides(now)
    reasons = _lease_reasons(i.model_dump(), others, overrides, principal)
    if auto:
        reasons = reasons + _auto_reasons(mac, i.ttl, now)
    if reasons:
        return JSONResponse({"admitted": False, "reasons": reasons}, status_code=409)
    if cur is not None and not replacing:
        return JSONResponse({"admitted": False, "reasons": ["device_already_leased"]}, status_code=409)
    ips = _lease_enforcement_ips(addrs)
    taken = _leased_ips(others)
    if taken.intersection(ips):
        return JSONResponse({"admitted": False, "reasons": ["device_already_leased"]}, status_code=409)
    if _foreign_override(overrides, None, {mac, *addrs, *_leased_ips([cur] if cur else [])}, principal):
        return JSONResponse({"admitted": False, "reasons": ["override_owned_by_another_principal"]}, status_code=409)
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
    lease = {"lease_id": mac, "device": i.device, "ips": ips, "cls": i.cls, "owner": i.owner, "reason": _clip(i.reason),
             "source": i.source, "granted_at": granted_at, "expires_at": granted_at + i.ttl}
    if replacing and principal is not None:
        error = _save_changed_lease(others + [lease], undo, cur, lease, addrs)
    else:
        error = _save_leases(others + [lease], undo)
    if error is None and auto:
        try:
            _ledger_add(mac, granted_at, lease["expires_at"], granted_at)
        except Exception:
            pass                                    # the ceiling then errs on the permissive side for this one grant
    return error or {"admitted": True, "enforcing": gate_open(), **lease}


@app.post("/v1/intents", status_code=201)
@_grant_locked
def add_intent(i: Intent, principal: str | None = Depends(auth)):
    """Grant a lease and report the requested deadline, granted_at + ttl."""
    _require_owner(i.owner, principal)
    _check_source(principal, i.source)
    ctx = {}
    result = _add_intent(i, principal, ctx)
    return _logged(result, ctx, ctx.get("event", "admit"))


def _renew(lease_id, owner, ttl, principal, ctx, *, source=None, reason=None, strict=False):
    now = time.time()
    active = [l for l in _lease_registry() if l["expires_at"] > now]
    cur = next((l for l in active if l["lease_id"] == lease_id), None)
    if cur is None:
        return JSONResponse({"admitted": False, "reasons": ["lease_not_found"]}, status_code=404)
    stored = cur.get("source", "api")                      # the origin of a lease never changes
    auto = stored == "auto" or _is_auto(principal, source)
    ctx.update(mac=lease_id, device=cur["device"], cls=cur["cls"], owner=owner, ttl=ttl,
               source="auto" if auto else (source or stored),
               reason=reason if reason is not None else cur.get("reason"))
    _require_owner(cur["owner"], principal)
    if cur["owner"] != owner:
        return JSONResponse({"admitted": False, "reasons": ["not_lease_owner"]}, status_code=409)
    if (strict or (source or "api") != "api") and not 1 <= ttl <= lim.max_lease_ttl:
        return _bad_ttl()
    others = [l for l in active if l["lease_id"] != lease_id]
    req = {"device": cur["device"], "cls": cur["cls"], "ttl": ttl, "owner": owner}
    overrides = _active_overrides(now)
    reasons = _lease_reasons(req, others, overrides, principal)
    if auto:
        reasons = reasons + _auto_reasons(lease_id, ttl, now)
    if reasons:
        return JSONResponse({"admitted": False, "reasons": reasons}, status_code=409)
    mac, addrs = device_addrs(cur["device"])            # privacy addresses rotate: renew what the device has now
    if mac != lease_id:
        return JSONResponse({"admitted": False, "reasons": ["device_not_found_on_lan"]}, status_code=404)
    ips = _lease_enforcement_ips(addrs)
    taken = _leased_ips(others)
    if taken.intersection(ips):
        return JSONResponse({"admitted": False, "reasons": ["device_already_leased"]}, status_code=409)
    if _foreign_override(overrides, None, {mac, *addrs, *cur["ips"]}, principal):
        return JSONResponse({"admitted": False, "reasons": ["override_owned_by_another_principal"]}, status_code=409)
    old_ips = sorted(_leased_ips([cur]) - taken)
    try:
        enf.renew_lease(lease_id, ips, ttl, old_ips=old_ips)      # ONE nft transaction: destroy and add, no gap
    except Exception as error:
        return _lease_failure("enforcement_failed", error)
    granted_at = time.time()
    lease = {**cur, "ips": ips, "granted_at": granted_at, "expires_at": granted_at + ttl, "source": stored,
             "reason": _clip(ctx["reason"])}
    undo = lambda: _restore_lease(cur, old_ips, ips)
    if principal is not None:
        error = _save_changed_lease(others + [lease], undo, cur, lease, addrs)
    else:
        error = _save_leases(others + [lease], undo)
    if error is None and auto:
        try:
            _ledger_add(lease_id, granted_at, lease["expires_at"], granted_at)
        except Exception:
            pass
    return error or {"admitted": True, "enforcing": gate_open(), **lease}


@app.put("/v1/intents/{lease_id}")
@_grant_locked
def renew_intent(lease_id: str, r: IntentRenew, principal: str | None = Depends(auth)):
    """Renew a lease and report the requested deadline, granted_at + ttl."""
    _require_owner(r.owner, principal)
    _check_source(principal, r.source)
    ctx = {}
    result = _renew(lease_id, r.owner, r.ttl, principal, ctx, source=r.source, reason=r.reason)
    return _logged(result, ctx, "renew")


@app.patch("/v1/intents/{lease_id}")
@_grant_locked
def adjust_intent(lease_id: str, a: IntentAdjust, principal: str | None = Depends(auth)):
    """Change the time left on a lease (delta_s or remaining_s) in one atomic kernel transaction."""
    _require_owner(a.owner, principal)
    _check_source(principal, a.source)
    if (a.delta_s is None) == (a.remaining_s is None):
        return JSONResponse({"admitted": False, "reasons": ["ttl_invalid: give exactly one of delta_s, remaining_s"]},
                            status_code=422)
    now = time.time()
    cur = next((l for l in _lease_registry() if l["lease_id"] == lease_id and l["expires_at"] > now), None)
    if cur is None:
        return _plain(JSONResponse({"admitted": False, "reasons": ["lease_not_found"]}, status_code=404))
    new = a.remaining_s if a.remaining_s is not None else round(cur["expires_at"] - now) + a.delta_s
    ctx = {}
    if not 1 <= new <= lim.max_lease_ttl:
        result = _bad_ttl()
        ctx.update(mac=lease_id, device=cur["device"], cls=cur["cls"], owner=a.owner, source=a.source, ttl=new,
                   reason=a.reason)
    else:
        result = _renew(lease_id, a.owner, new, principal, ctx, source=a.source, reason=a.reason or None, strict=True)
    return _logged(result, ctx, "adjust")


@app.get("/v1/intents", dependencies=[Depends(auth)])
@_grant_locked
def list_intents():
    return {"kernel": enf.leases(), "registry": [l for l in _lease_registry() if l["expires_at"] > time.time()]}


@app.delete("/v1/intents/{lease_id}")
@_grant_locked
def del_intent(lease_id: str, source: Source = "api", principal: str | None = Depends(auth)):
    leases = _lease_registry()
    now = time.time()
    matching = [l for l in leases if l["lease_id"] == lease_id]
    if not matching:
        _user_stop(lease_id, source, now)
        return {"revoked": lease_id}
    cur = next((l for l in matching if l["expires_at"] > now), matching[0])
    if cur.get("source") != "auto":                     # a user may cancel the system's own auto lease, not another user's
        _require_owner(cur["owner"], principal)
    others = [l for l in leases if l["lease_id"] != lease_id]
    if cur["expires_at"] <= now:
        error = _save_changed_lease(others, None, cur) if PRINCIPALS else _save_leases(others, None)
        return error or {"revoked": lease_id}
    ips = sorted(_leased_ips([cur]) - _leased_ips(l for l in others if l["expires_at"] > now))
    undo = lambda: _restore_lease(cur, ips, ips)
    try:
        enf.del_lease(lease_id, ips)
    except Exception as error:
        return _lease_failure("enforcement_failed", error, undo)
    error = _save_changed_lease(others, undo, cur) if PRINCIPALS else _save_leases(others, undo)
    if error is None:
        label = _labels().get(lease_id)
        _note("cancel", source=source, device=cur["device"], mac=lease_id, label=label, cls=cur["cls"],
              owner=cur["owner"], lease_source=cur.get("source", "api"), reason=cur.get("reason", ""))
        _user_stop(lease_id, source, now, cur["device"], label)
    return error or {"revoked": lease_id}


def _user_stop(mac, source, now, device=None, label=None):
    """A stop by anyone but the detector pauses auto leases for that device (invariant: user action beats auto)."""
    if source == "auto" or not MAC_RE.match(mac):
        return
    try:
        until = _suppress(mac, now)
    except Exception:
        return
    _note("suppress", source=source, device=device, mac=mac, label=label or _labels().get(mac), until=until)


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
        f.write(json.dumps({"t": time.time(), **o.model_dump(exclude={"source", "reason"})}) + "\n")


def _override_addr(value):
    addr = ipaddress.ip_address(value)
    if getattr(addr, "scope_id", None) is not None:
        raise ValueError("expected an unscoped address")
    return addr


def _override_authority(principal, ip, leases):
    if principal is None:
        return None, set()
    try:
        mac, addrs = device_addrs(ip, check=True) if leases or principal in ADMINS else (None, [])
    except (RuntimeError, OSError):
        raise HTTPException(503, "device_ownership_unavailable")
    matching = [lease for lease in leases if lease["lease_id"] == mac or
                ip in _leased_ips([lease]) or ip == str(ipaddress.ip_address(lease["device"]))]
    device_keys = {ip, mac, *addrs}
    for lease in matching:
        device_keys.update((lease["lease_id"], str(ipaddress.ip_address(lease["device"]))))
        device_keys.update(_leased_ips([lease]))
    if principal in ADMINS:
        return None, device_keys
    if any(lease["owner"] != principal for lease in matching):
        raise HTTPException(409, "device_already_leased")
    if not matching:
        raise HTTPException(403, "admin_required")
    return min(matching, key=lambda lease: lease["expires_at"]), device_keys


@app.post("/v1/overrides")
@_grant_locked
def override(o: Override, bg: BackgroundTasks, principal: str | None = Depends(auth)):
    """Apply a bounded correction in nftables before publishing it to the controller."""
    if o.cls not in policy.TIN:
        raise HTTPException(422, "cls must be one of %s" % list(policy.TIN))
    t_rx = time.time()
    tin = policy.TIN[o.cls]
    if o.flow:
        try:
            proto, lip, lport, wip, wport = o.flow
            lip, wip = _override_addr(lip), _override_addr(wip)
            lport, wport = int(lport), int(wport)
            if (not isinstance(proto, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", proto)
                    or lip.version != wip.version or not (0 <= lport <= 65535 and 0 <= wport <= 65535)):
                raise ValueError("invalid flow tuple")
            if principal is not None:
                # nftables accepts protocol numbers and aliases for the same key.
                number = int(proto) if proto.isdecimal() else socket.getprotobyname(proto.lower())
                if not 0 <= number <= 255:
                    raise ValueError("invalid protocol")
                proto = {6: "tcp", 17: "udp"}.get(number, str(number))
        except (TypeError, ValueError, OverflowError, OSError):
            raise HTTPException(422, "invalid flow tuple")
        key = (proto, str(lip), lport, str(wip), wport)
        ip = str(lip)
        name = "|".join(map(str, key))
        destroy = Enforcer.flow_destroy(key)

        def apply(mark, ttl):
            enf.nft_batch([destroy, Enforcer.flow_element(key, mark, ttl)])
    elif o.device:
        try:
            ip = name = str(_override_addr(o.device))
        except ValueError:
            raise HTTPException(422, "invalid device address")
        destroy = Enforcer.device_destroy(ip)

        def apply(mark, ttl):
            enf.override_device(ip, mark, ttl)
    else:
        raise HTTPException(422, "device or flow required")

    leases = [lease for lease in _lease_registry() if lease["expires_at"] > t_rx]
    lease, device_keys = _override_authority(principal, ip, leases)
    active = _active_overrides(t_rx)
    if _foreign_override(active, name, device_keys, principal):
        raise HTTPException(409, "override_owned_by_another_principal")
    previous = active.pop(name, None)
    renewing = previous is not None and previous.get("owner") == principal
    if renewing and time.monotonic() - _override_renewals.get(principal, float("-inf")) < lim.min_action_gap:
        raise HTTPException(429, "override_renewal_rate_limit")

    if o.cls in policy.PRIORITY_OVERRIDES:
        # Legacy lease labels all share the same bearer for override admission.
        if principal is None:
            leases = [{**lease, "owner": None} for lease in leases]
        grants = leases + _priority_overrides(active)
        reasons = policy.shield_priority({"owner": principal, "ttl": o.ttl}, grants, lim).reasons
        if not reasons and principal is not None:
            reasons = _priority_budget(len(grants) + 1)
        if reasons:
            return JSONResponse({"applied": False, "reasons": reasons}, status_code=409)
    deadline = min(t_rx + o.ttl, lease["expires_at"]) if lease else None
    timeout = override_timeout(deadline) if lease else o.ttl
    if timeout is None:
        raise HTTPException(403, "lease_expired")
    try:
        apply(tin, timeout)
    except Exception:
        raise HTTPException(503, "override_enforcement_failed")

    t_applied = time.time()
    until = deadline if lease else t_applied + o.ttl
    active[name] = {"cls": o.cls, "until": until, "owner": principal}
    if lease:
        active[name]["lease_id"] = lease["lease_id"]
    try:
        save(OVR, active)
    except Exception:
        try:
            remaining = override_timeout(previous["until"]) if previous else None
            if remaining is not None:
                apply(policy.TIN[previous["cls"]], remaining)
            else:
                enf.nft_batch([destroy])
        except Exception:
            raise HTTPException(503, "override_registry_write_failed_and_rollback_failed")
        raise HTTPException(503, "override_registry_write_failed")
    if renewing:
        _override_renewals[principal] = time.monotonic()
    poke_controller()
    _note("override", source=o.source, device=ip, cls=o.cls, owner=principal, ttl=o.ttl, expires_at=until,
          reason=_clip(o.reason))
    bg.add_task(write_label, o)
    return {"applied": True, "enforcing": gate_open(), "tin": policy.TIN_NAME[tin], "expires_at": until, "t_rx": t_rx, "apply_latency_s": round(t_applied - t_rx, 3)}


@app.delete("/v1/overrides/{device}")
@_grant_locked
def delete_override(device: str, source: Source = "api", principal: str | None = Depends(auth)):
    """Remove a device-wide classification override under the admission lock."""
    try:
        ip = str(_override_addr(device))
    except ValueError:
        raise HTTPException(422, "invalid device address")
    active = _active_overrides(time.time())
    previous = active.pop(ip, None)
    if previous is None:
        raise HTTPException(404, "override_not_found")
    if principal is not None and previous.get("owner") != principal and principal not in ADMINS:
        raise HTTPException(403, "override_owned_by_another_principal")
    try:
        enf.nft_batch([Enforcer.device_destroy(ip)])
    except KERNEL_ERRORS:
        raise HTTPException(503, "override_removal_failed")
    try:
        save(OVR, active)
    except OSError:
        try:
            remaining = override_timeout(previous["until"])
            if remaining is not None:
                enf.override_device(ip, policy.TIN[previous["cls"]], remaining)
        except KERNEL_ERRORS:
            raise HTTPException(503, "override_registry_write_failed_and_rollback_failed")
        raise HTTPException(503, "override_registry_write_failed")
    poke_controller()
    _note("override_reset", source=source, device=ip, owner=principal)
    return {"removed": True, "device": ip}


# ---- devices view, labels and intent timeline ----------------------------------------------------------------------
FLOWS_MAX_AGE_S = 10.0
LABEL_MAX = 40
LABELS_MAX = 256
TIMER_PRESETS = (900, 1800, 3600, 7200)


def _lan_devices():
    """{mac: [ip, ...]} for every neighbour the gateway can currently resolve (no FAILED or INCOMPLETE entries)."""
    devices = {}
    for line in sh("ip neigh show dev %s" % LAN, check=False).splitlines():
        fields = line.split()
        if len(fields) < 4 or "lladdr" not in fields or fields[-1] in ("FAILED", "INCOMPLETE"):
            continue
        try:
            addr = ipaddress.ip_address(fields[0])
            mac = fields[fields.index("lladdr") + 1].lower()
        except (ValueError, IndexError):
            continue
        if MAC_RE.match(mac):
            devices.setdefault(mac, set()).add(addr)
    return {mac: sorted(addrs, key=lambda a: (a.version, int(a))) for mac, addrs in devices.items()}


def _now_running(addrs, flows):
    """Dominant broad class of a device from the controller's flow table (class, confidence, tin and rate only)."""
    mine = {str(a) for a in addrs}
    rows = []
    for f in flows:
        key = f.get("key")
        if isinstance(key, list) and len(key) == 5:
            try:
                if str(ipaddress.ip_address(key[1])) in mine:
                    rows.append(f)
            except ValueError:
                continue
    if not rows:
        return None
    def rate(flow):
        return float(flow.get("rate_dn") or 0.0)

    firm = [f for f in rows if not f.get("abstain")]
    measured = [rate(f) for f in rows if f.get("rate_dn") is not None]
    out = {"flows": len(rows), "rate_mbit": round(sum(measured), 3) if measured else None}
    if not firm:
        top = max(rows, key=rate)
        return {**out, "cls": None, "abstained": True, "p": None, "tin": top.get("tin"), "ip": str(top["key"][1])}
    weight = {}
    for f in firm:
        c = f.get("cls") if f.get("cls") in policy.CLASSES else "other"
        weight[c] = weight.get(c, 0.0) + rate(f) + 1e-9
    cls = max(weight, key=weight.get)
    top = max((f for f in firm if (f.get("cls") if f.get("cls") in policy.CLASSES else "other") == cls),
              key=lambda f: (rate(f), f.get("p") or 0))
    return {**out, "cls": cls, "abstained": False, "p": round(float(top.get("p") or 0.0), 3), "tin": top.get("tin"),
            "ip": str(top["key"][1])}


@app.get("/v1/devices", dependencies=[Depends(auth)])
def devices():
    now = time.time()
    labels = _labels()
    snapshot = load(os.path.join(STATE_DIR, "flows.json"), {})
    fresh = isinstance(snapshot, dict) and isinstance(snapshot.get("t"), (int, float)) and 0 <= now - snapshot["t"] <= FLOWS_MAX_AGE_S
    flows = snapshot.get("flows", []) if fresh and isinstance(snapshot.get("flows"), list) else []
    leases = {l["lease_id"]: l for l in _read_registry_safe(LEASES, []) if l["expires_at"] > now}
    overrides = {}
    for key, record in _read_registry_safe(OVR, {}).items():
        if record["until"] > now and "|" not in key:
            overrides[key] = record
    out = []
    for mac, addrs in _lan_devices().items():
        lease = leases.get(mac)
        ips = {str(a) for a in addrs}
        ovr = next(({"cls": r["cls"], "until": r["until"], "device": k} for k, r in overrides.items() if k in ips), None)
        out.append({
            "mac": mac, "label": labels.get(mac),
            "ipv4": [str(a) for a in addrs if a.version == 4],
            "ipv6": [str(a) for a in addrs if a.version == 6 and not a.is_link_local],
            "now_running": _now_running(addrs, flows),
            "lease": None if lease is None else {k: lease.get(k) for k in ("cls", "owner", "reason", "granted_at", "expires_at")}
                                                | {"source": lease.get("source", "api"), "lease_id": mac},
            "override": ovr,
            "suppressed_until": _suppressed_until(mac, now),
        })
    out.sort(key=lambda d: (d["label"] or "~", d["mac"]))
    return {"t": now, "limits": {"ttl_min": 1, "ttl_max": lim.max_lease_ttl, "presets": list(TIMER_PRESETS),
                                 "label_max": LABEL_MAX}, "devices": out}


def _read_registry_safe(path, empty):
    try:
        data = _read_registry(path, empty)
    except (OSError, ValueError):
        return empty
    return data if isinstance(data, type(empty)) else empty


@app.put("/v1/devices/{mac}/label", dependencies=[Depends(auth)])
def set_label(mac: str, body: Label):
    mac = mac.lower()
    label = "".join(ch for ch in body.label if ch.isprintable()).strip()
    if not MAC_RE.match(mac):
        raise HTTPException(422, "invalid_mac")
    if len(label) > LABEL_MAX:
        raise HTTPException(422, "label_too_long(max %d)" % LABEL_MAX)
    with _GRANT_LOCK:
        labels = _labels()
        if label:
            if mac not in labels and len(labels) >= LABELS_MAX:
                raise HTTPException(409, "too_many_labels")
            labels[mac] = label
        else:
            labels.pop(mac, None)
        os.makedirs(DATA, exist_ok=True)
        path = os.path.join(DATA, "device_labels.json")
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(labels, f, ensure_ascii=False)
        os.replace(path + ".tmp", path)
    return {"mac": mac, "label": label or None}


@app.get("/v1/intent-events", dependencies=[Depends(auth)])
def intent_events(limit: int = 50):
    limit = max(1, min(limit, 200))
    return {"t": time.time(), "events": intent_log.present(intent_log.read_events(CTL_OUT), time.time(), limit)}


class NLRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=300, description="A priority request in plain words (English, Hindi or Hinglish)")
    parser: Literal["auto", "rules", "laya"] = Field("auto", description="auto = the rule parser (higher measured accuracy: 75 % vs 41 % action accuracy on the 227-utterance benchmark); laya = the on-device model when installed")


_NL_PARSERS = {}


def _nl_parser(choice):
    """The natural-language parsers of client/laya_intent. Laya is optional and loaded once; the reply names the parser that ran."""
    import importlib.util
    have_laya = importlib.util.find_spec("laya") is not None
    name = "rules" if choice == "auto" else choice
    if name == "laya" and not have_laya:
        raise HTTPException(503, "laya_not_installed")
    if name not in _NL_PARSERS:
        from client.laya_intent.laya_parser import LayaParser
        from client.laya_intent.rules import RulesParser
        _NL_PARSERS[name] = LayaParser() if name == "laya" else RulesParser()
    return _NL_PARSERS[name]


@app.post("/v1/intents/parse", dependencies=[Depends(auth)])
def parse_intent(req: NLRequest, request: Request):
    """Read-only: turn a sentence into a proposed intent. Nothing is applied; the client confirms and calls /v1/intents."""
    parser = _nl_parser(req.parser)
    labels = [l for l in _labels().values() if isinstance(l, str) and l]
    try:
        p = parser.parse(req.text, labels)
    except Exception as e:                                                    # a model failure is reported, never guessed
        raise HTTPException(502, f"parser_failed: {type(e).__name__}")
    return {"action": p.action, "cls": p.cls, "duration_s": p.duration_s, "target": p.target,
            "confidence": p.confidence, "parser": p.parser, "notes": list(p.notes),
            "requester": request.client.host if request.client else None, "max_ttl": lim.max_lease_ttl}


@app.get("/v1/flows", dependencies=[Depends(auth)])
def flows():
    return load(os.path.join(STATE_DIR, "flows.json"), {"flows": []})


@app.post("/v1/policy", status_code=202)
@_grant_locked
def push_policy(p: Policy, principal: str | None = Depends(auth)):
    if PRINCIPALS and principal not in ADMINS:
        raise HTTPException(403, "admin_required")
    req = {k: v for k, v in p.model_dump().items() if v is not None}
    v = policy.shield_policy(req, lim)
    if not v.ok:
        return JSONResponse({"accepted": False, "reasons": v.reasons}, status_code=409)
    save(os.path.join(STATE_DIR, "txn_request.json"), req)
    return {"accepted": True, "transaction": "prepare -> shadow-check -> apply -> read-back -> health window -> commit|rollback"}


@app.get("/v1/state")
def state(admin: bool = Depends(can_administer)):
    rates = {}
    for name, dev in (("rate_dl", LAN), ("rate_ul", WAN)):
        try:
            rates[name] = enf.read_rate(dev)
        except KERNEL_ERRORS:
            rates[name] = None
    heartbeat, status, _ = recovery_status(STATE_DIR, owner.read())
    return {**rates, "enforcer_available": all(rate is not None for rate in rates.values()),
            "lkg": load(os.path.join(STATE_DIR, "lkg.json"), {}).get("hash"), "heartbeat": heartbeat,
            **status, "can_administer": admin}


def admin_auth(authorization: str = Header(default="")):
    if (ADMIN_TOKEN and authorization.startswith("Bearer ")
            and hmac.compare_digest(authorization[7:].encode(), ADMIN_TOKEN.encode())):
        return "separate admin credential"
    principal = auth(authorization)
    if not _named_admin(authorization, principal):
        raise HTTPException(403, "admin_credential_required")
    return principal


def _queue_recovery(action, principal):
    record = owner.read()
    _, heartbeat, active = recovery_status(STATE_DIR, record)
    if action == "rollback" and (heartbeat["fsm"] == "SAFE" or (active and gate_status() is False)):
        raise HTTPException(409, "controller_safe_restart_required")
    if not active:
        raise HTTPException(409, "controller_unavailable")
    lkg_hash = load(os.path.join(STATE_DIR, "lkg.json"), {}).get("hash") if action == "rollback" else None
    if action == "rollback" and not lkg_hash:
        raise HTTPException(404, "no_lkg_policy_recorded")
    path = Path(STATE_DIR, "recovery_request.json")
    pending = load(path, {})
    now = time.time()
    if pending.get("epoch") == record["epoch"] and pending.get("expires_at", 0) > now:
        raise HTTPException(409, "recovery_already_queued")
    policy_path = Path(STATE_DIR, "txn_request.json")
    # Only the controller may invalidate this revision after accepting the recovery.
    try:
        policy_revision = owner.file_revision(policy_path)
        owner.write_json(path.name, {"action": action, "epoch": record["epoch"], "lkg_hash": lkg_hash,
                                     "expires_at": now + 10, "supersedes_policy": policy_revision})
    except OSError as error:
        raise HTTPException(503, "recovery_queue_write_failed") from error
    poke_controller()
    _note("recovery_queued", source="api", owner=principal, action=action, lkg_hash=lkg_hash)
    return {"accepted": True, "action": action, "lkg_hash": lkg_hash}


@app.post("/v1/rollback", status_code=202)
@_grant_locked
def manual_rollback(principal: str = Depends(admin_auth)):
    return _queue_recovery("rollback", principal)


@app.post("/v1/safe-reset", status_code=202)
@_grant_locked
def safe_reset(principal: str = Depends(admin_auth)):
    return _queue_recovery("safe_reset", principal)


@app.get("/v1/experiments/status")
def experiment_status(admin: bool = Depends(can_administer)):
    return {"state": rig_status(), "can_administer": admin}


@app.post("/v1/experiments/run", status_code=409)
@app.post("/v1/experiments/stop", status_code=409)
def experiment_launch_disabled(_: str = Depends(admin_auth)):
    raise HTTPException(409, "experiment_launch_disabled")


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


_UI_HEADERS = {"Content-Security-Policy": UI_CSP, "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
               "Cache-Control": "no-cache"}


def _ui_file(rel):
    """A file inside the built bundle, or None. Rejects traversal, hidden files and unknown types."""
    if not rel or any(part.startswith(".") for part in rel.split("/")):
        return None
    path = (UI_DIR / rel).resolve()
    if UI_DIR not in path.parents or not path.is_file() or path.suffix not in UI_TYPES:
        return None
    return path


@app.get("/v1/session", include_in_schema=False)
def local_session(request: Request):
    """Opt-in (HALO_DASHBOARD_AUTOLOGIN=1, off by default): sign the dashboard in automatically when it is opened
    on the gateway machine itself (a judge on localhost, or the hold-mode laptop). Enable it only on a single-user
    test machine: any local process can read the token while it is on. Refused behind a reverse proxy. Other LAN devices get 403 and still need the bearer token.
    Named-principal deployments (HALO_API_TOKENS) never hand out a token."""
    if PRINCIPALS or not TOKEN or os.environ.get("HALO_DASHBOARD_AUTOLOGIN") != "1":
        raise HTTPException(404, "auto_session_unavailable")
    if any(h in request.headers for h in ("forwarded", "x-forwarded-for", "x-real-ip")) or not _same_host(request):
        raise HTTPException(403, "auto_session_local_only")
    return JSONResponse({"token": TOKEN}, headers={"Cache-Control": "no-store"})


@app.get("/ui", include_in_schema=False)
def dashboard_redirect():
    return RedirectResponse("/ui/", status_code=308)


@app.get("/ui/{rel:path}", include_in_schema=False)
def dashboard(rel: str = ""):
    """The dashboard bundle. Unknown paths fall back to index.html (the app routes with the URL hash)."""
    path = _ui_file(rel) or _ui_file("index.html")
    if path is None:
        return HTMLResponse("<!doctype html><title>HALO</title><p>Dashboard not built. Run <code>npm run build:router</code> in ui/.</p>",
                            status_code=503, headers=_UI_HEADERS)
    return FileResponse(path, media_type=UI_TYPES[path.suffix], headers=_UI_HEADERS)


class GatewayMode(BaseModel):
    mode: str


class GatewayRate(BaseModel):
    mbit: StrictInt


EXPORT_MAX_BYTES = 200 * 1024 * 1024
_EXPORT_EXCLUDED_WORDS = ("token", "passphrase", "psk", "secret", "key")


def _same_host_direct(request: Request) -> bool:
    return not any(h in request.headers for h in ("forwarded", "x-forwarded-for", "x-real-ip")) and _same_host(request)


def _is_admin_request(authorization: str) -> bool:
    if (ADMIN_TOKEN and authorization.startswith("Bearer ")
            and hmac.compare_digest(authorization[7:].encode(), ADMIN_TOKEN.encode())):
        return True
    if PRINCIPALS and authorization.startswith("Bearer ") and authorization[7:] in PRINCIPALS:
        return _named_admin(authorization, PRINCIPALS[authorization[7:]])
    return False


def gateway_operator(request: Request, authorization: str = Header(default="")):
    """Require normal bearer auth plus either admin credential or direct same-host request."""
    if _is_admin_request(authorization):
        return "admin"
    principal = auth(authorization)
    if _same_host_direct(request):
        return principal or "local"
    raise HTTPException(403, "gateway_operator_required")


def _gateway_ctl() -> Path | None:
    raw = os.environ.get("HALO_GATEWAY_CTL", "").strip()
    return Path(raw) if raw else None


def _gateway_env(ctl: Path | None) -> str:
    if ctl is not None:
        return "live"
    raw = os.environ.get("HALO_ENVIRONMENT", "").strip().lower()
    return raw if raw in ("live", "emulated") else "none"


def _parse_gateway_mode(text: str) -> str:
    try:
        from hw.gateway import parse_mode
        return parse_mode(text)
    except ImportError:
        cleaned = text.strip().lower()
        if cleaned not in ("halo", "static"):
            raise ValueError("mode must be one of static, halo")
        return cleaned


def _parse_gateway_rate(value: int) -> int:
    try:
        from hw.gateway import parse_rate
        return parse_rate(str(value))
    except ImportError:
        if not 1 <= value <= 1000:
            raise ValueError("rate must be an integer from 1 to 1000 Mbit/s")
        return value


def _atomic_write_ctl(ctl_dir: Path, name: str, content: str) -> None:
    ctl_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=f".{name}-", dir=ctl_dir, text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(content)
        os.replace(tmp_path, ctl_dir / name)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def _read_passphrase(path_str: str) -> str | None:
    if not path_str:
        return None
    try:
        text = Path(path_str).read_text(encoding="utf-8")
    except OSError:
        return None
    for line in text.splitlines():
        if line.startswith("802-11-wireless-security.psk:"):
            psk = line.split(":", 1)[1]
            return psk or None
    return None


def _is_excluded_export_path(parts: tuple[str, ...]) -> bool:
    return any(word in part.lower() for part in parts for word in _EXPORT_EXCLUDED_WORDS)


@app.get("/v1/gateway", dependencies=[Depends(auth)])
def gateway_status(request: Request, authorization: str = Header(default="")):
    ctl = _gateway_ctl()
    env = _gateway_env(ctl)
    if ctl is not None:
        raw_rate = os.environ.get("HALO_GATEWAY_RATE_NOW", "").strip()
        payload = {
            "environment": env,
            "mode": os.environ.get("HALO_GATEWAY_MODE_NOW") or None,
            "rate_mbit": int(raw_rate) if raw_rate.isdigit() else None,
            "capacity_estimation": ("rtt_probing" if os.environ.get("HALO_RTT_PROBES") == "on"
                                    and os.environ.get("HALO_GATEWAY_MODE_NOW") == "halo" else "plan_rate_only"),
            "ssid": os.environ.get("HALO_WIFI_SSID") or None,
        }
    else:
        payload = {
            "environment": env,
            "mode": None,
            "rate_mbit": None,
            "capacity_estimation": "probing" if env == "emulated" else None,
            "ssid": None,
        }
    payload["can_operate"] = _same_host_direct(request) or _is_admin_request(authorization)
    return JSONResponse(payload, headers={"Cache-Control": "no-store"})


@app.get("/v1/gateway/wifi", dependencies=[Depends(gateway_operator)])
def gateway_wifi():
    if _gateway_ctl() is None:
        raise HTTPException(404, "gateway_not_live")
    ssid = os.environ.get("HALO_WIFI_SSID", "").strip()
    passphrase = _read_passphrase(os.environ.get("HALO_WIFI_PASSPHRASE_FILE", "").strip())
    if not ssid or not passphrase:
        raise HTTPException(404, "wifi_credentials_unavailable")
    return JSONResponse(
        {"ssid": ssid, "passphrase": passphrase},
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


@app.post("/v1/gateway/mode", status_code=202, dependencies=[Depends(gateway_operator)])
def set_gateway_mode(body: GatewayMode):
    try:
        mode = _parse_gateway_mode(body.mode)
    except ValueError as error:
        raise HTTPException(422, str(error))
    ctl = _gateway_ctl()
    if ctl is None:
        raise HTTPException(409, "gateway_not_live")
    _atomic_write_ctl(ctl, "mode", f"{mode}\n")
    return {"accepted": True, "restarting": True}


@app.post("/v1/gateway/rate", status_code=202, dependencies=[Depends(gateway_operator)])
def set_gateway_rate(body: GatewayRate):
    try:
        mbit = _parse_gateway_rate(body.mbit)
    except ValueError as error:
        raise HTTPException(422, str(error))
    ctl = _gateway_ctl()
    if ctl is None:
        raise HTTPException(409, "gateway_not_live")
    _atomic_write_ctl(ctl, "rate", f"{mbit}\n")
    return {"accepted": True, "restarting": True}


@app.post("/v1/gateway/stop", status_code=202, dependencies=[Depends(gateway_operator)])
def stop_gateway():
    ctl = _gateway_ctl()
    if ctl is None:
        raise HTTPException(409, "gateway_not_live")
    ctl.mkdir(mode=0o700, parents=True, exist_ok=True)
    (ctl / "stop").touch()
    return {"accepted": True}


@app.get("/v1/gateway/export", dependencies=[Depends(gateway_operator)])
def export_gateway():
    if _gateway_ctl() is None:
        raise HTTPException(409, "gateway_not_live")
    raw_dir = os.environ.get("HALO_RESULTS_DIR", "").strip()
    results_dir = Path(raw_dir) if raw_dir else None
    if results_dir is None or not results_dir.is_dir():
        raise HTTPException(409, "results_dir_unavailable")

    tmp = tempfile.SpooledTemporaryFile(max_size=4 * 1024 * 1024)
    try:
        total_bytes = 0
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            metrics_bytes = (json.dumps(dashboard_metrics.snapshot(), indent=2) + "\n").encode("utf-8")
            total_bytes += len(metrics_bytes)
            if total_bytes > EXPORT_MAX_BYTES:
                raise HTTPException(413, "export_too_large")
            archive.writestr("metrics.json", metrics_bytes)
            for root_str, dirs, files in os.walk(results_dir, followlinks=False):
                root_path = Path(root_str)
                rel_dir = root_path.relative_to(results_dir)
                dirs[:] = sorted(
                    d for d in dirs
                    if not (root_path / d).is_symlink() and not _is_excluded_export_path((*rel_dir.parts, d))
                )
                for name in sorted(files):
                    file_path = root_path / name
                    rel_file = rel_dir / name
                    if file_path.is_symlink() or _is_excluded_export_path(rel_file.parts) or rel_file.as_posix() == "metrics.json":
                        continue
                    try:
                        size = file_path.stat().st_size
                    except OSError:
                        continue
                    total_bytes += size
                    if total_bytes > EXPORT_MAX_BYTES:
                        raise HTTPException(413, "export_too_large")
                    archive.write(file_path, arcname=rel_file.as_posix())
        if tmp.tell() > EXPORT_MAX_BYTES:
            raise HTTPException(413, "export_too_large")
        tmp.seek(0)
    except Exception:
        tmp.close()
        raise

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    filename = f"halo-gateway-results-{stamp}.zip"

    def _iter_zip():
        try:
            while chunk := tmp.read(65536):
                yield chunk
        finally:
            tmp.close()

    return StreamingResponse(
        _iter_zip(),
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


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


_SITE_HEADERS = {**_UI_HEADERS, "Content-Security-Policy": SITE_CSP}


def _site_file(rel):
    """A file inside the built explainer site, or None (same rules as the dashboard bundle)."""
    if not rel or any(part.startswith(".") for part in rel.split("/")):
        return None
    path = (SITE_DIR / rel).resolve()
    if SITE_DIR not in path.parents or not path.is_file() or path.suffix not in {**UI_TYPES, **SITE_TYPES}:
        return None
    return path


@app.get("/", include_in_schema=False)
def site_index():
    """The explainer homepage when it has been built; otherwise straight to the dashboard."""
    path = _site_file("index.html")
    if path is None:
        return RedirectResponse("/ui/", status_code=307)
    return FileResponse(path, media_type=UI_TYPES[".html"], headers=_SITE_HEADERS)


@app.get("/{rel:path}", include_in_schema=False)
def site_file(rel: str):
    """Explainer assets, media and models. Registered last, so every API and /ui route takes precedence."""
    path = _site_file(rel)
    if path is None:
        raise HTTPException(404, "not_found")
    return FileResponse(path, media_type={**UI_TYPES, **SITE_TYPES}[path.suffix], headers=_SITE_HEADERS)


if __name__ == "__main__":
    import uvicorn
    warm_up()
    # NOT niced (deliberate, see docs/PRIORITY_SCHEME.md): the intent API is idle almost always, but user requests
    # (override/lease) must be served promptly; latency comes from the synchronous in-process nft write, not priority
    uvicorn.run(app, host=os.environ.get("HALO_API_BIND", "10.0.0.1"), port=8080, log_level="warning")
