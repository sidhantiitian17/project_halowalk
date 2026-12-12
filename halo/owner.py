"""Exclusive data-plane ownership and process identity for watchdog fencing."""
import fcntl, json, os, signal, stat, tempfile, time, uuid

STATE_DIR = os.environ.get("HALO_STATE", "/run/halo")


def acquire(create=True):
    path = os.path.join(STATE_DIR, "owner.lock")
    if create:
        os.makedirs(STATE_DIR, exist_ok=True)
    try:
        # 0600: flock works on a read-only descriptor, so anyone able to open this file could block owner and watchdog
        fd = os.open(path, os.O_RDWR | os.O_CLOEXEC | (os.O_CREAT if create else 0), 0o600)
    except FileNotFoundError:
        if not create:
            return None
        raise
    try:
        if os.fstat(fd).st_mode & 0o177:
            os.fchmod(fd, 0o600)                     # a file left by an earlier version
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return fd
    except BlockingIOError:
        os.close(fd)
        return None
    except OSError:
        os.close(fd)
        raise


def read():
    try:
        with open(os.path.join(STATE_DIR, "owner.lock")) as f:
            rec = json.load(f)
        if (isinstance(rec["epoch"], str) and rec["epoch"] and
                type(rec["pid"]) is int and rec["pid"] > 0 and
                type(rec["start_ticks"]) is int and rec["start_ticks"] > 0 and
                type(rec["started"]) in (int, float) and 0 < rec["started"] < float("inf")):
            return rec
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return None


def start_ticks(pid):
    with open("/proc/%d/stat" % pid) as f:
        return int(f.read().rsplit(")", 1)[1].split()[19])


def publish(fd, started):
    pid = os.getpid()
    rec = {"epoch": uuid.uuid4().hex, "pid": pid, "start_ticks": start_ticks(pid), "started": started}
    # Keep the record size stable so a crash cannot leave a suffix from the previous epoch.
    blob = json.dumps(rec).encode().ljust(512)
    if os.pwrite(fd, blob, 0) != len(blob):
        raise OSError("short owner record write")


def heartbeat_age(rec):
    try:
        beat = os.stat(os.path.join(STATE_DIR, "heartbeat"))
        now = time.time()
        if stat.S_ISREG(beat.st_mode) and beat.st_size and rec["started"] < beat.st_mtime <= now:
            return now - beat.st_mtime
    except OSError:
        pass
    return None


def open_safe_latch(state_dir):
    return os.open(os.path.join(state_dir, "safe.lock"), os.O_CREAT | os.O_RDONLY | os.O_CLOEXEC, 0o600)


def latch_safe(fd):
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def safe_latched(state_dir):
    """Observe the live controller's SAFE latch without waiting for it."""
    try:
        with open(os.path.join(state_dir, "safe.lock"), "rb") as latch:
            fcntl.flock(latch, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    except OSError:
        pass
    return False


def holds_lock(rec):
    """Check that the recorded process still holds the current owner inode."""
    try:
        if rec is None or start_ticks(rec["pid"]) != rec["start_ticks"]:
            return False
        st = os.stat(os.path.join(STATE_DIR, "owner.lock"))
        lock_id = "%02x:%02x:%d" % (os.major(st.st_dev), os.minor(st.st_dev), st.st_ino)
        with open("/proc/locks") as f:
            return any(line.split()[1:6] == ["FLOCK", "ADVISORY", "WRITE", str(rec["pid"]), lock_id]
                       for line in f) and read() == rec
    except (OSError, ValueError, KeyError, IndexError):
        return False


def fence(rec):
    """Signal only the recorded controller, using its pinned process identity."""
    if rec is None:
        raise RuntimeError("missing controller identity")
    pid = rec["pid"]
    pidfd = os.pidfd_open(pid)
    try:
        if start_ticks(pid) != rec["start_ticks"]:
            raise RuntimeError("controller start time changed")
        with open("/proc/%d/cmdline" % pid, "rb") as f:
            argv = f.read().split(b"\0")
        # Find Python's entry point, excluding arguments to a script or to -c.
        args = iter(argv[1:])
        entry = next((a for a in args if a in (b"-m", b"-c") or not a.startswith(b"-")), b"")
        if not ((entry == b"-m" and next(args, b"") == b"halo.controller") or
                any(a == b"halo/controller.py" or a.endswith(b"/halo/controller.py") for a in (argv[0], entry))):
            raise RuntimeError("recorded process is not the controller")
        # Match the holder as well as the record, including the window before a new epoch is published.
        st = os.stat(os.path.join(STATE_DIR, "owner.lock"))
        lock_id = "%02x:%02x:%d" % (os.major(st.st_dev), os.minor(st.st_dev), st.st_ino)
        with open("/proc/locks") as f:
            held = any(line.split()[1:6] == ["FLOCK", "ADVISORY", "WRITE", str(pid), lock_id] for line in f)
        if not held or read() != rec:
            raise RuntimeError("controller ownership changed")
        signal.pidfd_send_signal(pidfd, signal.SIGKILL)
    finally:
        os.close(pidfd)


def file_revision(path):
    """Identify an atomically replaced request while holding the grant lock."""
    try:
        info = os.stat(path)
    except FileNotFoundError:
        return None
    return [info.st_dev, info.st_ino, info.st_ctime_ns]


def write_json(name, rec):
    with tempfile.NamedTemporaryFile(mode="w", dir=STATE_DIR, delete=False) as f:
        try:
            json.dump(rec, f)
            os.fchmod(f.fileno(), 0o644)
            f.close()
            os.replace(f.name, os.path.join(STATE_DIR, name))
        finally:
            try:
                os.unlink(f.name)
            except FileNotFoundError:
                pass
