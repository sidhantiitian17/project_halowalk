"""Router entry point for the Halo API: runs halo/api.py on the stdlib FastAPI subset in halo/compat,
served by http.server.ThreadingHTTPServer. No FastAPI, pydantic or uvicorn needed.

    python3 -m halo.lite_server            # binds HALO_API_BIND (default 127.0.0.1), port HALO_API_PORT (8080)
"""
import os, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

COMPAT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "compat")
MAX_BODY = 1 << 20


def load_app():
    if COMPAT not in sys.path:
        sys.path.insert(0, COMPAT)
    from halo import api
    return api.app


def make_handler(app):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "halo"
        sys_version = ""

        def log_message(self, *a):
            pass

        def _serve(self):
            n = int(self.headers.get("content-length") or 0)
            if n > MAX_BODY:
                self.send_error(413)
                return
            body = self.rfile.read(n) if n else b""
            server = self.connection.getsockname()[:2]
            resp = app.handle(self.command, self.path, self.headers.items(), body, self.client_address[:2], server)
            self.send_response(resp.status_code)
            chunks = None
            if "content-length" not in {k.lower() for k in resp.headers}:
                chunks = list(resp.iter_body())
                resp.headers["content-length"] = str(sum(len(c) for c in chunks))
            for k, v in resp.headers.items():
                self.send_header(k, v)
            self.end_headers()
            if self.command == "HEAD":
                return
            for c in chunks if chunks is not None else resp.iter_body():
                self.wfile.write(c)

        do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = _serve

    return Handler


def serve(host=None, port=None, app=None):
    host = host or os.environ.get("HALO_API_BIND", "127.0.0.1")
    port = int(port or os.environ.get("HALO_API_PORT", "8080"))
    srv = ThreadingHTTPServer((host, port), make_handler(app or load_app()))
    srv.daemon_threads = True
    return srv


if __name__ == "__main__":
    serve().serve_forever()
