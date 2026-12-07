"""Bearer-token HTTP client for the HALO-Walk intent API (standard library only)."""
import json, socket, urllib.error, urllib.request
from urllib.parse import urlparse


class Gateway:
    def __init__(self, base, token, timeout=5.0):
        self.base, self._token, self.timeout = base.rstrip("/"), token, timeout

    def request(self, method, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.base + path, data=data, method=method, headers={
            "Authorization": "Bearer " + self._token, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read() or b"{}")
            except ValueError:
                return e.code, {}

    def devices(self):
        status, body = self.request("GET", "/v1/devices")
        if status != 200:
            raise RuntimeError("cannot list devices (HTTP %s)" % status)
        return body

    def local_ip(self):
        """The LAN address this device uses to reach the gateway (the 'requesting device')."""
        host = urlparse(self.base).hostname
        with socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect((host, 9))
            return s.getsockname()[0]
