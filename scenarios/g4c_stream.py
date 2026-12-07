#!/usr/bin/env python3
"""G4C stream client: a receiver-paced TCP download at a fixed rate (default 2.5 Mbit/s) from the WAN chunk_server
(`GET n`), i.e. a call that fell back to TCP/443. The receive buffer is small and the client reads one quantum per
tick, so TCP flow control holds the wire rate near the target; the conntrack byte count still crosses the elephant
threshold after roughly 26 s. Writes per-second goodput (t,mbps) to --out on exit.

  g4c_stream.py --dst 10.9.0.2 --dport 443 --sport 41443 --rate 2.5 --dur 110 --out stream.csv
"""
import argparse, socket, time


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--dst", required=True)
    p.add_argument("--dport", type=int, default=443)
    p.add_argument("--sport", type=int, default=0)
    p.add_argument("--rate", type=float, default=2.5, help="Mbit/s")
    p.add_argument("--dur", type=float, default=110.0)
    p.add_argument("--out", default="")
    a = p.parse_args()
    s = socket.socket(socket.AF_INET6 if ":" in a.dst else socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 65536)
    if a.sport:
        s.bind(("", a.sport))
    s.connect((a.dst, a.dport))
    s.sendall(b"GET %d\n" % (1 << 40))
    tick = 0.02
    quantum = int(a.rate * 1e6 / 8 * tick)
    t0 = time.time()
    nxt, rows, sec, got = t0, [], 1, 0
    s.settimeout(2.0)
    while time.time() - t0 < a.dur:
        need = quantum
        try:
            while need > 0:
                d = s.recv(need)
                if not d:
                    need = -1
                    break
                need -= len(d)
                got += len(d)
        except (socket.timeout, OSError):
            pass
        if need < 0:
            break
        nxt += tick
        time.sleep(max(0.0, nxt - time.time()))
        if time.time() - t0 >= sec:
            rows.append((sec, got * 8 / 1e6))
            sec, got = sec + 1, 0
    if a.out:
        with open(a.out, "w") as f:
            f.write("t,mbps\n")
            for t, m in rows:
                f.write("%d,%.3f\n" % (t, m))
    s.close()


if __name__ == "__main__":
    main()
