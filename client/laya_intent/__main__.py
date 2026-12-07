"""python -m client.laya_intent --gateway http://10.0.0.1:8080 "next 1 hour meri call smooth rakho" """
import argparse, os, select, sys

from .app import IntentApp
from .gateway import Gateway
from .rules import RulesParser


def main(argv=None):
    ap = argparse.ArgumentParser(prog="laya_intent")
    ap.add_argument("text", nargs="*")
    ap.add_argument("--gateway", default=os.environ.get("HALO_GATEWAY", "http://10.0.0.1:8080"))
    ap.add_argument("--parser", choices=("rules", "laya"), default="rules")
    ap.add_argument("--device-ip", default=None, help="this device's LAN address (default: route to the gateway)")
    ap.add_argument("--owner", default="user")
    ap.add_argument("--save-history", default=None, help="opt in: append utterances and outcomes to this local file")
    a = ap.parse_args(argv)
    token = os.environ.get("HALO_API_TOKEN", "")
    if not token:
        sys.exit("set HALO_API_TOKEN")
    gw = Gateway(a.gateway, token)
    if a.parser == "laya":
        from .laya_parser import LayaParser
        parser = LayaParser()
    else:
        parser = RulesParser()
    app = IntentApp(gw, parser, a.device_ip or gw.local_ip(), owner=a.owner, history_path=a.save_history,
                    confirm=lambda q: input(q + " [y/N] ").strip().lower() in ("y", "yes", "haan", "ha"))
    text = " ".join(a.text) or input("What do you want? ")
    outcome = app.handle(text)
    print(outcome.message)
    if outcome.undo:
        print("Type u and Enter within %d s to undo." % app.undo_s)
        ready, _, _ = select.select([sys.stdin], [], [], app.undo_s)
        if ready and sys.stdin.readline().strip().lower() == "u":
            print(outcome.undo())
    return 0


if __name__ == "__main__":
    sys.exit(main())
