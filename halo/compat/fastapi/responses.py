"""Response classes of the FastAPI subset (see halo/compat/README.md)."""
import json, os


class Response:
    media_type = None

    def __init__(self, content=b"", status_code=200, headers=None, media_type=None):
        self.status_code = status_code
        self.headers = dict(headers or {})
        if media_type or self.media_type:
            self.headers.setdefault("content-type", media_type or self.media_type)
        self.body = self.render(content)

    def render(self, content):
        if content is None:
            return b""
        return content if isinstance(content, bytes) else str(content).encode()

    def iter_body(self):
        yield self.body


class JSONResponse(Response):
    media_type = "application/json"

    def render(self, content):
        return json.dumps(content, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


class HTMLResponse(Response):
    media_type = "text/html; charset=utf-8"


class PlainTextResponse(Response):
    media_type = "text/plain; charset=utf-8"


class RedirectResponse(Response):
    def __init__(self, url, status_code=307, headers=None):
        super().__init__(b"", status_code, {**(headers or {}), "location": str(url)})


class FileResponse(Response):
    def __init__(self, path, status_code=200, headers=None, media_type=None, filename=None):
        self.path = str(path)
        h = dict(headers or {})
        if filename:
            h.setdefault("content-disposition", 'attachment; filename="%s"' % filename)
        h["content-length"] = str(os.path.getsize(self.path))
        super().__init__(b"", status_code, h, media_type or "application/octet-stream")

    def iter_body(self):
        with open(self.path, "rb") as f:
            while True:
                b = f.read(65536)
                if not b:
                    return
                yield b


class StreamingResponse(Response):
    def __init__(self, content, status_code=200, headers=None, media_type=None):
        self.stream = content
        super().__init__(b"", status_code, headers, media_type)

    def iter_body(self):
        for b in self.stream:
            yield b if isinstance(b, bytes) else str(b).encode()
