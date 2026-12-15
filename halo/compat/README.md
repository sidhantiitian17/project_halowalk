# halo/compat — stdlib stand-ins for FastAPI and pydantic (router build)

OpenWrt has no packages for FastAPI, pydantic (Rust core) or uvicorn. On a router, `halo/lite_server.py` puts this
folder first on `sys.path`, so `halo/api.py` runs unchanged on the small subset implemented here, served by
`http.server.ThreadingHTTPServer`. Only what `halo/api.py` uses is implemented. The laptop build never imports it.

`HALO_COMPAT=1 pytest tests_halo` runs the API test files against this subset (see tests_halo/conftest.py).
