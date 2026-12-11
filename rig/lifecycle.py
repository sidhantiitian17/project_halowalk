"""Lifecycle coordination for the rig's fixed Linux namespace names."""
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path

LOCK = Path("/run/halo_rig.lock")
MANIFEST = Path("/run/halo_rig")
DIRTY = Path("/run/halo_rig.cleanup_failed")
NETNS = Path("/run/netns")
NAMESPACES = ("sw", "gw", "modem", "isp", "wan", "laptop", "gamer", "tv1", "tv2", "tv3", "pc", "phone", "backup")
LOCK_ENV = "HALO_RIG_LOCK_FD"
CLEANUP_FAILURE = 74
CANCELLED = 130


def rig_is_clean():
    for path in (MANIFEST, *(NETNS / name for name in NAMESPACES)):
        try:
            path.lstat()
        except FileNotFoundError:
            continue
        return False
    return True


@contextmanager
def lifecycle_lock(inherited=None):
    if inherited is not None:
        fd = int(inherited)
        if not os.path.samestat(os.fstat(fd), LOCK.stat()):
            raise RuntimeError("Invalid inherited rig lifecycle lock")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield fd
        return
    with LOCK.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield lock.fileno()


def rig_command(fd):
    return {"env": {**os.environ, LOCK_ENV: str(fd)}, "pass_fds": (fd,)}
