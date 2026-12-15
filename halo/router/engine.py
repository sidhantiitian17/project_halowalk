"""Start the Halo engine on a router: an owned nft marking table, then the controller and watchdog processes.
Mirrors hw/run.py start_arm() + hw/controller.py without the laptop-only parts (no Wi-Fi AP, no journal)."""
import json, os, re, sys, uuid
from functools import partial

from halo.router.platform import sh


def _tables():
    rc, out = sh(["nft", "-j", "-a", "list", "tables"])
    return json.loads(out)["nftables"] if rc == 0 else []


def table_handle(table="halo"):
    for obj in _tables():
        t = obj.get("table", {})
        if t.get("family") == "inet" and t.get("name") == table:
            return t.get("handle")
    return None


def marked_table_handle(marker, table="halo"):
    handle = table_handle(table)
    if handle is None:
        return None
    rc, out = sh(["nft", "-j", "-a", "list", "table", "inet", table], check=True)
    objs = json.loads(out)["nftables"]
    if not any(o.get("counter", {}).get("name") == marker for o in objs):
        raise RuntimeError("nft table ownership unverified: inet %s" % table)
    return handle


def create_marking_table(lan, wan):
    """-> (marker, handle) of a freshly created `inet halo` table carrying a unique owner counter"""
    from halo.enforcer import nft_table
    marker = "rt_owner_" + uuid.uuid4().hex
    rules = "create table inet halo\nadd counter inet halo %s\n" % marker + nft_table((lan, wan))
    rc, echo = sh(["nft", "-e", "-a", "-f", "-"], payload=rules)
    if rc:
        raise RuntimeError("could not create nft table inet halo")
    handles = set(re.findall(r"^(?:add|create) table inet halo # handle ([1-9][0-9]*)$", echo, re.MULTILINE))
    if len(handles) != 1:
        raise RuntimeError("nft create did not echo a unique table handle")
    handle = int(handles.pop())
    if marked_table_handle(marker) != handle:
        raise RuntimeError("could not verify new nft table inet halo")
    return marker, handle


def _verify(marker, handle):
    if marked_table_handle(marker) != handle:
        raise RuntimeError("nft table identity changed: inet halo")


def controller_main():
    """python3 -m halo.router.engine <marker> <handle> <controller args...>"""
    from halo import controller
    from halo.enforcer import Enforcer
    marker, handle = sys.argv[1], int(sys.argv[2])
    del sys.argv[1:3]
    controller.main(enforcer_factory=partial(Enforcer, verify_preinstalled_table=partial(_verify, marker, handle)))


if __name__ == "__main__":
    controller_main()
