"""Minimal FastAPI subset for halo/api.py on routers (see halo/compat/README.md). Synchronous handlers only."""
import inspect, json, re, typing
from urllib.parse import parse_qs, urlsplit

from pydantic import BaseModel, ValidationError, _coerce
from fastapi.responses import JSONResponse, Response


class HTTPException(Exception):
    def __init__(self, status_code, detail=None, headers=None):
        super().__init__(detail)
        self.status_code, self.detail, self.headers = status_code, detail, headers


class _Dep:
    def __init__(self, fn):
        self.dependency = fn


def Depends(fn=None):
    return _Dep(fn)


class _Header:
    def __init__(self, default=None):
        self.default = default


def Header(default=None, **_):
    return _Header(default)


class BackgroundTasks:
    def __init__(self):
        self.tasks = []

    def add_task(self, fn, *a, **kw):
        self.tasks.append((fn, a, kw))

    def run(self):
        for fn, a, kw in self.tasks:
            fn(*a, **kw)


class _Headers(dict):
    """case-insensitive header map (keys stored lower-case)"""

    def __init__(self, items=()):
        super().__init__((k.lower(), v) for k, v in items)

    def get(self, k, d=None):
        return super().get(k.lower(), d)

    def __contains__(self, k):
        return super().__contains__(k.lower())

    def __getitem__(self, k):
        return super().__getitem__(k.lower())


class _Client:
    def __init__(self, host, port):
        self.host, self.port = host, port


class Request:
    def __init__(self, method, target, headers, body, client, server):
        u = urlsplit(target)
        self.method, self.path, self.body_bytes = method, u.path, body
        self.headers = _Headers(headers)
        self.query_params = {k: v[-1] for k, v in parse_qs(u.query, keep_blank_values=True).items()}
        self.client = _Client(*client) if client else None
        self.scope = {"server": server, "client": client, "path": u.path, "method": method}

    async def body(self):  # pragma: no cover - api.py does not await it
        return self.body_bytes


class _Route:
    def __init__(self, method, path, fn, status_code, dependencies, response_class):
        self.method, self.fn, self.status_code = method, fn, status_code
        self.dependencies, self.response_class = dependencies or [], response_class
        pat, self.params = "", []
        for part in re.split(r"(\{[^}]+\})", path):
            if part.startswith("{"):
                name, _, conv = part[1:-1].partition(":")
                self.params.append(name)
                pat += "(?P<%s>%s)" % (name, ".*" if conv == "path" else "[^/]+")
            else:
                pat += re.escape(part)
        self.rx = re.compile("^%s$" % pat)


def _validation(errs):
    return JSONResponse({"detail": errs}, status_code=422)


class FastAPI:
    def __init__(self, title="", version="", **_):
        self.routes = []
        self.title, self.version = title, version

    def _add(self, method, path, status_code=None, dependencies=None, response_class=None, **_):
        def deco(fn):
            self.routes.append(_Route(method, path, fn, status_code, dependencies, response_class))
            return fn
        return deco

    def get(self, path, **kw):
        return self._add("GET", path, **kw)

    def post(self, path, **kw):
        return self._add("POST", path, **kw)

    def put(self, path, **kw):
        return self._add("PUT", path, **kw)

    def patch(self, path, **kw):
        return self._add("PATCH", path, **kw)

    def delete(self, path, **kw):
        return self._add("DELETE", path, **kw)

    # ------------------------------------------------------------------ dispatch
    def _call(self, fn, req, path_args, bg, cache, body_state):
        hints = typing.get_type_hints(fn, include_extras=False)
        kwargs, errs = {}, []
        for name, p in inspect.signature(fn).parameters.items():
            tp, d = hints.get(name, p.annotation), p.default
            if isinstance(d, _Dep):
                dep = d.dependency
                if dep not in cache:
                    cache[dep] = self._call(dep, req, path_args, bg, cache, body_state)
                kwargs[name] = cache[dep]
            elif isinstance(d, _Header):
                kwargs[name] = req.headers.get(name.replace("_", "-"), d.default)
            elif tp is Request:
                kwargs[name] = req
            elif tp is BackgroundTasks:
                kwargs[name] = bg
            elif isinstance(tp, type) and issubclass(tp, BaseModel):
                if body_state.get("err"):
                    raise ValidationError(body_state["err"])
                try:
                    kwargs[name] = tp.model_validate(body_state["json"])
                except ValidationError as e:
                    errs += e.errors()
            elif name in path_args:
                try:
                    kwargs[name] = _coerce(tp, path_args[name], ("path", name)) if tp is not inspect._empty else path_args[name]
                except ValidationError as e:
                    errs += e.errors()
            elif name in req.query_params:
                try:
                    kwargs[name] = _coerce(tp, req.query_params[name], ("query", name)) if tp is not inspect._empty else req.query_params[name]
                except ValidationError as e:
                    errs += e.errors()
            elif d is not inspect._empty:
                kwargs[name] = d
            else:
                errs.append({"type": "missing", "loc": ["query", name], "msg": "Field required"})
        if errs:
            raise ValidationError(errs)
        return fn(**kwargs)

    def handle(self, method, target, headers, body=b"", client=("127.0.0.1", 0), server=("127.0.0.1", 80)):
        """-> Response (with BackgroundTasks already run)"""
        req = Request(method, target, headers, body, client, server)
        allowed = False
        for r in self.routes:
            m = r.rx.match(req.path)
            if not m:
                continue
            if r.method != method and not (method == "HEAD" and r.method == "GET"):
                allowed = True
                continue
            return self._run(r, req, m.groupdict())
        if allowed:
            return JSONResponse({"detail": "Method Not Allowed"}, status_code=405)
        return JSONResponse({"detail": "Not Found"}, status_code=404)

    def _run(self, r, req, path_args):
        bg, cache, body_state = BackgroundTasks(), {}, {"json": None}
        if req.body_bytes:
            try:
                body_state["json"] = json.loads(req.body_bytes)
            except ValueError:
                body_state["err"] = [{"type": "json_invalid", "loc": ["body"], "msg": "JSON decode error"}]
        try:
            for d in r.dependencies:
                self._call(d.dependency, req, path_args, bg, cache, body_state)
            out = self._call(r.fn, req, path_args, bg, cache, body_state)
        except HTTPException as e:
            return JSONResponse({"detail": e.detail}, status_code=e.status_code, headers=e.headers)
        except ValidationError as e:
            return _validation(e.errors())
        if isinstance(out, Response):
            resp = out
        elif r.response_class is not None:
            resp = r.response_class(out, status_code=r.status_code or 200)
        else:
            resp = JSONResponse(out, status_code=r.status_code or 200)
        bg.run()
        return resp
