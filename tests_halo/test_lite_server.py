"""Router API stack: halo/api.py on halo/compat (stdlib FastAPI/pydantic subset) behind halo/lite_server.py."""
import json, os, subprocess, sys, threading, urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
API_TESTS = ["test_autointent.py", "test_dashboard_live_actions.py", "test_ctl_fastpath.py", "test_m4_api.py",
             "test_gateway_api.py", "test_dashboard.py", "test_local_session.py", "test_sentinel.py",
             "test_intent_layer_api.py", "test_s4_r5.py", "test_site_serving.py", "test_s4_findings.py"]


@pytest.mark.skipif(os.environ.get("HALO_COMPAT") == "1", reason="already running under compat")
def test_api_suite_passes_on_stdlib_subset():
    env = {**os.environ, "HALO_COMPAT": "1"}
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                        *["tests_halo/" + f for f in API_TESTS]], cwd=ROOT, env=env, capture_output=True, text=True,
                       timeout=600)
    assert r.returncode == 0, r.stdout[-3000:]


def test_compat_modules_are_the_stdlib_ones():
    code = ("import sys; sys.path.insert(0, %r); import fastapi, pydantic; "
            "print(fastapi.__file__); print(pydantic.__file__)" % str(ROOT / "halo/compat"))
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert out.count(str(ROOT / "halo/compat")) == 2


def test_lite_server_serves_routes_over_a_real_socket():
    sys.path.insert(0, str(ROOT / "halo/compat"))
    try:
        import importlib
        fa = importlib.import_module("fastapi")
        if not fa.__file__.startswith(str(ROOT / "halo/compat")):
            pytest.skip("real FastAPI already imported in this process")
        from halo import lite_server
        app = fa.FastAPI()

        @app.get("/v1/echo/{name}")
        def echo(name: str, n: int = 1):
            return {"name": name, "n": n}

        srv = lite_server.serve("127.0.0.1", 0, app)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        base = "http://127.0.0.1:%d" % srv.server_address[1]
        with urllib.request.urlopen(base + "/v1/echo/x?n=3") as r:
            assert r.status == 200 and json.loads(r.read()) == {"name": "x", "n": 3}
        try:
            urllib.request.urlopen(base + "/v1/echo/x?n=abc")
        except urllib.error.HTTPError as e:
            assert e.code == 422
        srv.shutdown()
    finally:
        sys.path.remove(str(ROOT / "halo/compat"))
