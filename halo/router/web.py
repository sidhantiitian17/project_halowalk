"""Router web front-end: halo/api.py (on the stdlib subset) plus login, setup and enable/disable routes.

Sign-in uses the router's own admin password: it is checked by rpcd through uhttpd's /ubus endpoint (the same check
LuCI uses), never stored by Halo. A good password gets an HttpOnly session cookie; the dashboard then asks
/v1/session for its API token, which is only handed out to a signed-in browser.
"""
import json, os, secrets, threading, time, urllib.request

from halo import lite_server

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
SESSION_S = 12 * 3600
LOGIN_WINDOW_S, LOGIN_MAX = 60, 5
UBUS_URL = os.environ.get("HALO_UBUS_URL", "http://127.0.0.1/ubus")
_sessions, _attempts, _lock = {}, [], threading.Lock()
# Sessions survive the API restarts the service does after enable/disable (kept in RAM-backed /var/run, mode 0600).
SESSIONS_FILE = os.path.join(os.environ.get("HALO_ROUTER_RUN", "/var/run/halo"), "sessions.json")


def _load_sessions():
    try:
        with open(SESSIONS_FILE) as f:
            data = json.load(f)
        return {k: float(v) for k, v in data.items() if isinstance(k, str) and len(k) >= 32}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def _save_sessions():
    try:
        os.makedirs(os.path.dirname(SESSIONS_FILE), mode=0o700, exist_ok=True)
        tmp = SESSIONS_FILE + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(_sessions, f)
        os.replace(tmp, SESSIONS_FILE)
    except OSError:
        pass
_NOCACHE = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"}
PAGE_CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; "
            "frame-ancestors 'self'; base-uri 'none'; form-action 'self'")


def check_router_password(password, url=UBUS_URL):
    """True when rpcd accepts root/password. The session it creates is destroyed straight away."""
    def rpc(params):
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "call", "params": params}).encode()
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.loads(r.read())
    out = rpc(["0" * 32, "session", "login", {"username": "root", "password": password, "timeout": 30}])
    res = out.get("result") or []
    if len(res) == 2 and res[0] == 0 and res[1].get("ubus_rpc_session"):
        try:
            rpc([res[1]["ubus_rpc_session"], "session", "destroy", {}])
        except Exception:
            pass
        return True
    return False


def _rate_limited(now):
    with _lock:
        _attempts[:] = [t for t in _attempts if now - t < LOGIN_WINDOW_S]
        if len(_attempts) >= LOGIN_MAX:
            return True
        _attempts.append(now)
        return False


def new_session(now=None):
    now = now or time.time()
    sid = secrets.token_urlsafe(32)
    with _lock:
        for k in [k for k, t in _sessions.items() if t < now]:
            del _sessions[k]
        _sessions[sid] = now + SESSION_S
        _save_sessions()
    return sid


def valid_session(cookie_header, now=None):
    now = now or time.time()
    for part in (cookie_header or "").split(";"):
        k, _, v = part.strip().partition("=")
        if k == "halo_sid":
            with _lock:
                exp = _sessions.get(v)
            return bool(exp and exp > now)
    return False


def _cookie(sid, max_age):
    return "halo_sid=%s; Path=/; HttpOnly; SameSite=Strict; Max-Age=%d" % (sid, max_age)


def install(app, api):
    """add the router routes to api.app (first, so they take precedence over the laptop ones)"""
    from fastapi import Depends, Header, HTTPException, Request
    from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
    from pydantic import BaseModel, Field
    from halo.router import netstate, platform, service

    before = len(app.routes)

    class Login(BaseModel):
        password: str = Field(..., min_length=1, max_length=256)

    class Enable(BaseModel):
        plan_dl: int = Field(..., ge=1, le=1000)
        plan_ul: int = Field(..., ge=1, le=1000)
        mode: str = "halo"
        approve: bool = False

    def page(name):
        return FileResponse(os.path.join(STATIC, name), media_type="text/html; charset=utf-8",
                            headers={**_NOCACHE, "Content-Security-Policy": PAGE_CSP, "X-Frame-Options": "SAMEORIGIN"})

    def signed_in(request: Request):
        if not valid_session(request.headers.get("cookie")):
            raise HTTPException(401, "login_required")
        return True

    def json_post(request: Request):
        """state-changing routes take JSON only: a cross-site form cannot send it without a CORS preflight"""
        if not (request.headers.get("content-type") or "").startswith("application/json"):
            raise HTTPException(415, "json_required")
        return True

    @app.get("/")
    def root(request: Request):
        if not valid_session(request.headers.get("cookie")):
            return RedirectResponse("/login", status_code=303)
        st = _status()
        return RedirectResponse("/ui/" if st.get("enabled") else "/setup", status_code=303)

    @app.get("/login")
    def login_page():
        return page("login.html")

    @app.get("/setup")
    def setup_page(request: Request):
        if not valid_session(request.headers.get("cookie")):
            return RedirectResponse("/login", status_code=303)
        return page("setup.html")

    @app.get("/router-static/{name}")
    def static_file(name: str):
        types = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml"}
        ext = os.path.splitext(name)[1]
        path = os.path.join(STATIC, name)
        if "/" in name or name.startswith(".") or ext not in types or not os.path.isfile(path):
            raise HTTPException(404, "not_found")
        return FileResponse(path, media_type=types[ext], headers={"Cache-Control": "no-cache"})

    @app.get("/about")
    def about():
        path = api._site_file("index.html")
        if path is None:
            return RedirectResponse("/ui/", status_code=307)
        return FileResponse(path, media_type="text/html; charset=utf-8", headers=api._SITE_HEADERS)

    @app.post("/v1/router/login", dependencies=[Depends(json_post)])
    def login(body: Login):
        if _rate_limited(time.time()):
            raise HTTPException(429, "too_many_attempts_wait_a_minute")
        try:
            ok = check_router_password(body.password)
        except Exception:
            raise HTTPException(503, "router_login_service_unavailable")
        if not ok:
            raise HTTPException(401, "wrong_password")
        return JSONResponse({"ok": True}, headers={**_NOCACHE, "Set-Cookie": _cookie(new_session(), SESSION_S)})

    @app.post("/v1/router/logout")
    def logout(request: Request):
        for part in (request.headers.get("cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == "halo_sid":
                with _lock:
                    _sessions.pop(v, None)
                    _save_sessions()
        return JSONResponse({"ok": True}, headers={**_NOCACHE, "Set-Cookie": _cookie("", 0)})

    @app.get("/v1/session")
    def session(request: Request):
        if not valid_session(request.headers.get("cookie")):
            return JSONResponse({"detail": "login_required", "login": "/login"}, status_code=401, headers=_NOCACHE)
        return JSONResponse({"token": service.router_token()}, headers=_NOCACHE)

    def _status():
        try:
            with open(service.STATUS) as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    @app.get("/v1/router/status", dependencies=[Depends(signed_in)])
    def status():
        return JSONResponse({"status": _status(), "config": service.config(), "doctor": platform.doctor(),
                             "lan_address": platform.lan_address()}, headers=_NOCACHE)

    @app.get("/v1/router/plan", dependencies=[Depends(signed_in)])
    def plan():
        lan, wan = platform.lan_device(), platform.wan_device()
        snap = netstate.load_snapshot() or {
            "lan": lan, "wan": wan, "sqm": platform.sqm_enabled_sections(),
            "offload": {k: platform.uci_get("firewall.@defaults[0].%s" % k) for k in netstate.OFFLOAD_KEYS}}
        return JSONResponse({"changes": netstate.plan(snap), "lan": lan, "wan": wan}, headers=_NOCACHE)

    @app.post("/v1/router/enable", status_code=202, dependencies=[Depends(json_post), Depends(signed_in)])
    def enable(body: Enable):
        if not body.approve:
            raise HTTPException(400, "approval_required")
        if body.mode not in ("halo", "static"):
            raise HTTPException(422, "mode must be halo or static")
        service.uci_set(plan_dl=body.plan_dl, plan_ul=body.plan_ul, mode=body.mode, failures=0, enabled=1)
        return {"accepted": True}

    @app.post("/v1/router/disable", status_code=202, dependencies=[Depends(json_post), Depends(signed_in)])
    def disable():
        service.uci_set(enabled=0)
        return {"accepted": True}

    added = app.routes[before:]
    del app.routes[before:]
    app.routes[:0] = added
    return app


def build_app():
    _sessions.update(_load_sessions())
    app = lite_server.load_app()
    from halo import api
    return install(app, api)


def main():
    srv = lite_server.serve(app=build_app())
    srv.serve_forever()


if __name__ == "__main__":
    main()
