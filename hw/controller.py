"""Start the controller with a marking table already owned by the hardware arm."""

from functools import partial
import sys

from halo import controller
from halo.enforcer import Enforcer
from hw import state
from hw.common import Runner


def verify_table(run, marker, handle):
    if state.marked_table_handle(run, marker) != handle:
        raise RuntimeError("nft table identity changed: inet halo")


def main():
    marker, handle = sys.argv[1:3]
    del sys.argv[1:3]
    verify = partial(verify_table, Runner(), marker, int(handle))
    controller.main(enforcer_factory=partial(Enforcer, verify_preinstalled_table=verify))


if __name__ == "__main__":
    main()
