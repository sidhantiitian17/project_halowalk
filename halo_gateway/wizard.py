"""Local browser-based guided setup wizard for HALO-Walk gateway."""

import hmac
import inspect
import os
from pathlib import Path
import secrets
import subprocess
import threading
import time
from typing import Literal
import urllib.parse

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, Field, StrictInt

from halo_gateway import doctor, launcher
from hw import common, gateway

BIND_HOST = "127.0.0.1"
BIND_PORT = 8090
ALLOWED_HOSTS = frozenset({f"{BIND_HOST}:{BIND_PORT}", f"localhost:{BIND_PORT}"})
CSP = "default-src 'self'; script-src 'self'; style-src 'self'"
IDLE_TIMEOUT_S = 20 * 60.0
TERMINAL_EXIT_DELAY_S = 60.0
FALLBACK_DASHBOARD_URL = "http://10.43.0.1:8080/ui/#/dashboard/gateway"
STATIC_DIR = Path(__file__).with_name("wizard_static")


class StartRequest(BaseModel):
    rate: StrictInt = Field(ge=gateway.RATE_MIN, le=gateway.RATE_MAX)
    mode: Literal["halo", "static"]
    approve: bool = False
    uplink: Literal["auto", "wifi", "ethernet"] = "auto"


class WizardSession:
    """Thread-safe lifecycle and launch state for one setup wizard session."""

    def __init__(
        self,
        *,
        now=time.monotonic,
        idle_timeout_s=IDLE_TIMEOUT_S,
        terminal_exit_delay_s=TERMINAL_EXIT_DELAY_S,
    ):
        self.lock = threading.Lock()
        self.now = now
        self.idle_timeout_s = float(idle_timeout_s)
        self.terminal_exit_delay_s = float(terminal_exit_delay_s)
        self.state = "idle"
        self.ready_line = None
        self.dashboard_url = None
        self.journal_tail = []
        self.error = None
        self.last_activity = now()
        self.terminal_at = None

    def touch(self):
        with self.lock:
            self.last_activity = self.now()

    def begin_start(self):
        with self.lock:
            if self.state != "idle":
                return False
            self.state = "starting"
            self.last_activity = self.now()
            return True

    def finish(self, result):
        with self.lock:
            if result.ok:
                self.state = "ready"
                self.ready_line = result.ready_line
                self.dashboard_url = result.dashboard_url or FALLBACK_DASHBOARD_URL
            else:
                self.state = "failed"
                self.error = result.error or "Gateway failed to start."
                self.journal_tail = list(result.journal_tail)
            self.terminal_at = self.now()

    def progress(self):
        with self.lock:
            payload = {"state": self.state}
            if self.ready_line is not None:
                payload["ready_line"] = self.ready_line
            if self.dashboard_url is not None:
                payload["dashboard_url"] = self.dashboard_url
            if self.journal_tail:
                payload["journal_tail"] = list(self.journal_tail)
            if self.error:
                payload["error"] = self.error
            return payload

    def should_exit(self):
        with self.lock:
            current = self.now()
            if self.terminal_at is not None:
                return (current - self.terminal_at) >= self.terminal_exit_delay_s
            return (current - self.last_activity) >= self.idle_timeout_s


def validate_bind(host, port):
    """Refuse any bind address other than 127.0.0.1:8090."""
    if host != BIND_HOST or port != BIND_PORT:
        raise ValueError(f"setup wizard may only bind to {BIND_HOST}:{BIND_PORT} (got {host}:{port})")


def open_desktop_browser(url, *, environ=os.environ, popen=subprocess.Popen):
    """Best-effort launch of xdg-open as SUDO_USER; never runs browser as root and ignores failures."""
    sudo_user = str(environ.get("SUDO_USER") or "").strip()
    if not sudo_user or sudo_user == "root":
        return False
    cmd = ["runuser", "-u", sudo_user, "--", "xdg-open", url]
    browser_env = {}
    for key in ("DISPLAY", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR"):
        value = environ.get(key)
        if value:
            browser_env[key] = value
    if environ.get("PATH"):
        browser_env["PATH"] = environ["PATH"]
    try:
        popen(
            cmd,
            env=browser_env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return True
    except Exception:
        return False


def build_plan(report):
    """Derive uplink, ethernet presence, change list, and defaults from a doctor report."""
    checks = {c["id"]: c for c in report.get("checks", ())}
    uplink_check = checks.get("uplink", {})
    detail = uplink_check.get("detail", "")
    parsed = doctor.parse_uplink_detail(detail)

    eth_check = checks.get("ethernet", {})
    eth_present = bool(eth_check.get("ok"))
    eth_detail = eth_check.get("detail", "")
    eth_ifaces = (
        [item.strip() for item in eth_detail[len("present: "):].split(",") if item.strip()]
        if eth_detail.startswith("present: ")
        else []
    )
    return {
        "verdict": report.get("verdict", doctor.VERDICT_NOT_READY),
        "uplink": {
            "kind": parsed["kind"],
            "interface": parsed["interface"],
            "ssid": parsed["ssid"],
            "has_default_route": parsed["has_default_route"],
            "carrier": parsed["carrier"],
            "dns": parsed["dns"],
            "sta_associated": parsed["sta_associated"],
            "ok": bool(uplink_check.get("ok")),
            "detail": detail,
        },
        "ethernet": {
            "present": eth_present,
            "interfaces": eth_ifaces,
            "detail": eth_detail,
            "supported": parsed["kind"] == "ethernet",
            "note": "" if parsed["kind"] == "ethernet" else "available when Ethernet carries the IPv4 default route",
        },
        "changes": launcher.change_list(report),
        "defaults": {
            "rate": gateway.DEFAULT_RATE,
            "mode": gateway.DEFAULT_MODE,
        },
    }


def _default_launch(doctor_fn):
    def _run(rate, mode, uplink="auto"):
        return launcher.launch(rate, mode, uplink=uplink, doctor_fn=doctor_fn)

    return _run


def _call_launch(runner, rate, mode, uplink):
    sig = inspect.signature(runner)
    if "uplink" in sig.parameters or any(
        param.kind == inspect.Parameter.VAR_KEYWORD for param in sig.parameters.values()
    ):
        return runner(rate, mode, uplink=uplink)
    return runner(rate, mode)


def create_app(
    *,
    token=None,
    doctor_fn=doctor.run_doctor,
    launch_fn=None,
    session=None,
    static_dir=STATIC_DIR,
    start_thread=None,
):
    """Create the token-protected, loopback-only FastAPI application for the setup wizard."""
    secret = token or secrets.token_urlsafe(24)
    state = session or WizardSession()
    runner = _default_launch(doctor_fn) if launch_fn is None else launch_fn
    static_root = Path(static_dir)

    app = FastAPI(title="HALO-Walk Setup Wizard", docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def security_middleware(request: Request, call_next):
        host = request.headers.get("host", "").strip().lower()
        path = request.url.path
        if host not in ALLOWED_HOSTS:
            response = JSONResponse({"detail": "invalid host header"}, status_code=403)
        elif request.method == "POST":
            provided = request.headers.get("x-halo-setup-token", "")
            content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            if not provided or not hmac.compare_digest(provided, secret):
                response = JSONResponse({"detail": "missing or invalid setup token"}, status_code=401)
            elif content_type != "application/json":
                response = JSONResponse({"detail": "Content-Type must be application/json"}, status_code=415)
            else:
                state.touch()
                response = await call_next(request)
        else:
            if path.startswith("/api/"):
                provided = request.headers.get("x-halo-setup-token", "")
            else:
                provided = request.query_params.get("t", "")
            if not provided or not hmac.compare_digest(provided, secret):
                response = JSONResponse({"detail": "missing or invalid setup token"}, status_code=401)
            else:
                if path != "/api/progress":
                    state.touch()
                response = await call_next(request)

        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.get("/")
    def index():
        html = (static_root / "index.html").read_text(encoding="utf-8")
        encoded = urllib.parse.quote(secret, safe="")
        return HTMLResponse(html.replace("__HALO_TOKEN__", encoded))

    @app.get("/wizard.js")
    def wizard_js():
        js = (static_root / "wizard.js").read_text(encoding="utf-8")
        return Response(content=js, media_type="text/javascript; charset=utf-8")

    @app.get("/wizard.css")
    def wizard_css():
        css = (static_root / "wizard.css").read_text(encoding="utf-8")
        return Response(content=css, media_type="text/css; charset=utf-8")

    @app.get("/api/doctor")
    def api_doctor():
        return JSONResponse(doctor_fn())

    @app.get("/api/plan")
    def api_plan():
        return JSONResponse(build_plan(doctor_fn()))

    @app.post("/api/start")
    def api_start(body: StartRequest):
        if not body.approve:
            raise HTTPException(400, "approval required")
        report = doctor_fn()
        if report.get("verdict") != doctor.VERDICT_LIVE:
            raise HTTPException(409, f"host verdict is {report.get('verdict')} (need {doctor.VERDICT_LIVE})")
        if not state.begin_start():
            raise HTTPException(409, "gateway start already initiated in this wizard session")

        def _worker():
            try:
                result = _call_launch(runner, body.rate, body.mode, body.uplink)
            except Exception as error:
                result = launcher.LaunchResult(ok=False, error=str(error))
            state.finish(result)

        if start_thread is not None:
            start_thread(_worker)
        else:
            threading.Thread(target=_worker, name="halo-wizard-launch", daemon=True).start()
        return JSONResponse({"state": "starting"}, status_code=202)

    @app.get("/api/progress")
    def api_progress():
        return JSONResponse(state.progress())

    return app


def create_server(app, *, host=BIND_HOST, port=BIND_PORT):
    """Build a uvicorn Server bound strictly to 127.0.0.1:8090."""
    validate_bind(host, port)
    import uvicorn

    config = uvicorn.Config(app, host=host, port=port, log_level="warning", lifespan="off")
    return uvicorn.Server(config)


def serve_wizard(
    *,
    host=BIND_HOST,
    port=BIND_PORT,
    root_check=common.root_only,
    doctor_fn=doctor.run_doctor,
    launch_fn=None,
    environ=os.environ,
    open_browser=open_desktop_browser,
    server_factory=None,
    now=time.monotonic,
    idle_timeout_s=IDLE_TIMEOUT_S,
    terminal_exit_delay_s=TERMINAL_EXIT_DELAY_S,
    poll_interval_s=1.0,
    print_fn=print,
    **_,
):
    """Start the loopback setup wizard server and exit on timeout, completion+60s, or Ctrl-C."""
    validate_bind(host, port)
    root_check()
    token = secrets.token_urlsafe(24)
    session = WizardSession(
        now=now,
        idle_timeout_s=idle_timeout_s,
        terminal_exit_delay_s=terminal_exit_delay_s,
    )
    app = create_app(
        token=token,
        doctor_fn=doctor_fn,
        launch_fn=launch_fn,
        session=session,
    )
    url = f"http://{host}:{port}/?t={token}"
    print_fn(f"Open this address in your browser: {url}", flush=True)
    open_browser(url, environ=environ)

    server = create_server(app, host=host, port=port) if server_factory is None else server_factory(app, host, port)
    stop_event = threading.Event()

    def _watchdog():
        while not stop_event.wait(poll_interval_s):
            if session.should_exit():
                server.should_exit = True
                break

    watchdog = threading.Thread(target=_watchdog, name="halo-wizard-watchdog", daemon=True)
    watchdog.start()
    try:
        server.run()
    except KeyboardInterrupt:
        pass
    finally:
        stop_event.set()
        watchdog.join(timeout=1.0)
    return 0
