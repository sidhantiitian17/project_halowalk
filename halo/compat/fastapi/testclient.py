"""TestClient for the FastAPI subset: same call shape as starlette's (client host 'testclient', Host 'testserver')."""
import json as _json
from urllib.parse import urlencode


class _Resp:
    def __init__(self, r):
        self.status_code = r.status_code
        self.headers = {k.lower(): v for k, v in r.headers.items()}
        self.content = b"".join(r.iter_body())
        self.headers.setdefault("content-length", str(len(self.content)))

    @property
    def text(self):
        return self.content.decode("utf-8", "replace")

    def json(self):
        return _json.loads(self.content)


class _URL:
    def __init__(self, host, port):
        self.host, self.port = host, port

    def copy_with(self, host=None, port=None, **_):
        return _URL(self.host if host is None else host, self.port if port is None else port)


class TestClient:
    __test__ = False

    def __init__(self, app, base_url="http://testserver", client=("testclient", 50000), **_):
        self.app, self.client_addr = app, client
        host = base_url.split("://", 1)[1].rstrip("/")
        self.base_url = _URL(host.split(":")[0], int(host.split(":")[1]) if ":" in host else 80)
        self.headers = {"host": host}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def request(self, method, url, json=None, headers=None, params=None, content=None, data=None, follow_redirects=True, **_):
        if params:
            url += ("&" if "?" in url else "?") + urlencode(params)
        body = b""
        h = dict(self.headers)
        if json is not None:
            body = _json.dumps(json).encode()
            h["content-type"] = "application/json"
        elif content is not None:
            body = content if isinstance(content, bytes) else str(content).encode()
        elif data is not None:
            body = urlencode(data).encode() if isinstance(data, dict) else data
        h.update({k.lower(): v for k, v in (headers or {}).items()})
        server = (self.base_url.host, self.base_url.port)
        for _hop in range(5):
            r = _Resp(self.app.handle(method.upper(), url, h.items(), body, self.client_addr, server))
            if follow_redirects and r.status_code in (301, 302, 303, 307, 308) and "location" in r.headers:
                url = r.headers["location"]
                continue
            return r
        return r

    def get(self, url, **kw):
        return self.request("GET", url, **kw)

    def post(self, url, **kw):
        return self.request("POST", url, **kw)

    def put(self, url, **kw):
        return self.request("PUT", url, **kw)

    def patch(self, url, **kw):
        return self.request("PATCH", url, **kw)

    def delete(self, url, **kw):
        return self.request("DELETE", url, **kw)
