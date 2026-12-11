"""Read the namespace rig status without controlling CLI experiments."""
from pathlib import Path

RIG_MANIFEST = Path("/run/halo_rig")
GATEWAY_NAMESPACE = Path("/run/netns/gw")


def rig_status() -> str:
    """The CLI records the gateway namespace identity when setting up the rig."""
    try:
        manifest = RIG_MANIFEST.read_text()
    except FileNotFoundError:
        return "idle"
    except (OSError, UnicodeError):
        return "unavailable"

    gateway = [fields for fields in map(str.split, manifest.splitlines()) if fields[:1] == ["gw"]]
    if not gateway:
        return "unavailable"  # The manifest can be incomplete during setup.
    try:
        identity = GATEWAY_NAMESPACE.stat()
    except OSError:
        return "unavailable"
    if gateway == [["gw", f"{identity.st_dev}:{identity.st_ino}"]]:
        return "rig_active"
    return "unavailable"
