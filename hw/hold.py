"""Hold the W23 hybrid HALO arm up for interactive dashboard testing (real phone on venue Wi-Fi, emulated WAN).

Reuses the reviewed W23 hybrid stage unchanged (preflight, guard rules, namespace WAN, servers, checkpoint and
verified restore); only the 3 x 3 trial loop is replaced by one long HALO arm plus the intent API serving /ui/.

    sudo env HALO_PYTHON=... python -B -m hw.hold            # dashboard at http://<wlo1 address>:8080/ui/
    echo 8  | sudo tee /run/halo-hold/rate                    # emulated WAN download capacity, Mbit/s (1..100)
    sudo touch /run/halo-hold/stop                            # tear down; restore is verified against the snapshot

The dashboard and admin credentials are written separately under /run/halo-hold (root only).
Results land in hw/results/<timestamp>/hybrid/halo/hold.
"""
import os
import secrets
import sys
import time
from pathlib import Path

from hw import run as hw, run_w23 as w23, state

CTL = Path("/run/halo-hold")
MAX_HOLD_S = float(os.environ.get("HALO_HOLD_MAX_S", 4 * 3600))


def _control():
    CTL.mkdir(mode=0o700, exist_ok=True)
    for name in ("stop", "rate"):
        (CTL / name).unlink(missing_ok=True)
    tokens = []
    for name in ("token", "admin-token"):
        token = secrets.token_hex(16)
        fd = os.open(CTL / name, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w") as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(token + "\n")
        tokens.append(token)
    return tuple(tokens)


def hold_trials(run, out, mode, wan, network, server, *, wire_server=None, budget=None):
    folder = out / "halo" / "hold"
    hw.mkdir(run, out / "halo")
    hw.mkdir(run, folder)
    hw.describe(run, folder, mode, **{"class": w23.CLASSES[mode]}, arm="halo", rep=0, server=wire_server or server,
                path_server=server, lan=network.lan, wan=wan, client=network.client, targets=list(network.targets),
                step=True, plan_mbit=list(w23.PLAN), interactive=True)
    token, admin_token = ("dry-run-token", "dry-run-admin-token") if run.dry else _control()
    with hw.checkpoint(run, folder / "host") as (before, journal), hw.services() as processes:
        if not run.dry:
            state.check_original(before, wan=wan, lan=network.lan, wifi=True)
        journal.claim(modules=True)
        processes.callback(run.call, *hw.htb_class(w23.PEER, 20, "change"))
        hw.start_arm(run, folder, mode, "halo", wan, journal, processes, network=network, rates=w23.PLAN,
                     proof_flow=(network.client, server, 5201))
        api_env = {"HALO_LAN": network.lan, "HALO_WAN": wan, "HALO_LAN_CIDRS": network.subnet,
                   "HALO_STATE": str(folder / "halo-state"), "HALO_CTL_OUT": str(folder / "controller"),
                   "HALO_DATA_DIR": str(folder / "api-data"), "HALO_API_TOKEN": token, "HALO_DASHBOARD_AUTOLOGIN": "1",
                   "HALO_API_BIND": network.host_source or "127.0.0.1", "HALO_API_ADMIN_TOKEN": admin_token}
        if site_dir := os.environ.get("HALO_SITE_DIR"):
            api_env["HALO_SITE_DIR"] = site_dir
        hw.mkdir(run, folder / "api-data")
        processes.enter_context(run.service(w23.PYTHON, "-m", "halo.api", env=api_env, log=folder / "api.log"))
        if run.dry:
            return True
        print(f"HOLD READY: http://{api_env['HALO_API_BIND']}:8080/ui/  "
              f"token: {CTL / 'token'}  admin credential: {CTL / 'admin-token'}", flush=True)
        deadline = time.monotonic() + MAX_HOLD_S
        with (folder / "rate-changes.log").open("a") as rates:
            while not (CTL / "stop").exists() and time.monotonic() < deadline:
                rate_file = CTL / "rate"
                if rate_file.exists():
                    text = rate_file.read_text().strip()
                    rate_file.unlink()
                    try:
                        mbit = float(text)
                        if not 1 <= mbit <= 100:
                            raise ValueError
                    except ValueError:
                        rates.write(f"{time.time():.3f} rejected {text!r}\n")
                    else:
                        run.call(*hw.htb_class(w23.PEER, mbit, "change"))
                        rates.write(f"{time.time():.3f} dl_capacity_mbit {mbit}\n")
                    rates.flush()
                time.sleep(0.5)
        (CTL / "token").unlink(missing_ok=True)
    return True


def main():
    w23.trials = hold_trials          # venue_stage resolves trials() from the module at call time
    sys.argv = [sys.argv[0], "hybrid", *sys.argv[1:]]
    w23.main()


if __name__ == "__main__":
    main()
