"""Standalone Termux workload. Stream this file to python3 over SSH."""

import argparse
from array import array
from concurrent.futures import ThreadPoolExecutor
import fcntl
import ipaddress
import json
import re
import secrets
import socket
import struct
import subprocess
import sys
import time

SOURCE = "10.42.0.104"
PROBE_PORT = 27015
DURATION = 22
DOWNLOAD_BYTES = 60_000_000
UPLOAD_BYTES = 12_000_000
USB_BYTES = 10_000_000   # speed.cloudflare.com __down returns 403 above ~10 MB (observed 2026-12-06: 12 MB -> 403, 10 MB -> 200)
USB_PROBE_BYTES = 32_768
PUBLIC_HOST = "speed.cloudflare.com"
PHYSICAL_TARGETS = ("192.168.1.1", "1.1.1.1")
PING_INTERVAL = 0.2
PING = ("ping", "-n", "-c", "1", "-W", "1", "-I", SOURCE)
PING_RTT = re.compile(r"\btime([=<])\s*(\d+(?:\.\d+)?)\s*ms\b")
SIOCGIFCONF = 0x8912
SO_BINDTODEVICE = getattr(socket, "SO_BINDTODEVICE", 25)


def emit(data):
    print(json.dumps(data, sort_keys=True), flush=True)


def bind_device(sock, device):
    sock.setsockopt(socket.SOL_SOCKET, SO_BINDTODEVICE, device.encode() + b"\0")


def lease_device(source):
    # Android can restrict netlink to privileged apps. SIOCGIFCONF lists IPv4 addresses.
    ifconf = struct.Struct("@iP")
    ifreq_size = 40 if struct.calcsize("P") == 8 else 32
    addresses = array("B", bytes(ifreq_size * 16))
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        while True:
            pointer, length = addresses.buffer_info()
            result = fcntl.ioctl(sock, SIOCGIFCONF, ifconf.pack(length, pointer))
            used, _ = ifconf.unpack(result)
            if length - used >= ifreq_size:
                break
            addresses.extend(bytes(length))
        devices = set()
        for offset in range(0, used, ifreq_size):
            name, family, packed = struct.unpack_from("@16sH2x4s", addresses, offset)
            if family == socket.AF_INET and socket.inet_ntoa(packed) == source:
                devices.add(name.rstrip(b"\0").decode())
        if len(devices) != 1:
            raise RuntimeError(f"expected one interface holding Wi-Fi lease {source}, got {sorted(devices)}")
        device = devices.pop()
        bind_device(sock, device)
        return device


def commands(mode, direction, server, *, source=None, device=None):
    source = SOURCE if source is None else source
    if mode == "hybrid":
        return ["iperf3", "-4", "-B", source, *(["--bind-dev", device] if device else []),
                "-c", server, "-p", "5201", "-P", "4",
                "-t", str(DURATION), "--connect-timeout", "3000", "-J"] + (["-R"] if direction == "download" else [])
    down = direction == "download"
    sizes = {"usb": USB_BYTES, "usb-probe": USB_PROBE_BYTES}
    download_bytes = sizes.get(mode, DOWNLOAD_BYTES)
    endpoint = f"__down?bytes={download_bytes}" if down else "__up"
    return ["curl", "-q", "-4", "--interface", device or source, "--noproxy", "*", "--http1.1", "--fail", "--silent",
            "--show-error", "--connect-timeout", "8", "--max-time", "60", "--max-filesize", str(download_bytes if down else 65536),
            "--resolve", f"{PUBLIC_HOST}:443:{server}", "--output", "/dev/null", "--write-out", "%{json}",
            *(["--header", "Content-Type: application/octet-stream", "--header", "Expect:", "--data-binary", "@-"]
              if not down else []), f"https://{PUBLIC_HOST}/{endpoint}"]


def ping(target, device=None):
    result = subprocess.run([*PING[:-1], device or PING[-1], target], capture_output=True, text=True, timeout=3)
    match = PING_RTT.search(result.stdout)
    if result.returncode not in (0, 1) or (result.returncode == 0 and not match) or (result.returncode and result.stderr):
        raise RuntimeError(f"ping {target} failed to run: {result.stderr.strip()} {result.stdout.strip()}")
    return float(match[2]) if match else None


def ping_series(targets, process, start, device=None):
    def sample(target):
        sent = time.monotonic() - start
        return {"target": target, "sent_s": sent, "rtt_ms": ping(target, device)}

    probes, active = [], set()
    workers = 16
    with ThreadPoolExecutor(max_workers=workers) as pool:
        while process.poll() is None:
            active = {probe for probe in active if not probe.done()}
            if len(active) + len(targets) <= workers:
                batch = [pool.submit(sample, target) for target in targets]
                active.update(batch)
                probes.extend(batch)
            time.sleep(PING_INTERVAL)
    return [probe.result() for probe in probes]


def udp_series(server, process, start, device=None):
    samples, pending = [], {}
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        if device:
            bind_device(sock, device)
        sock.bind((SOURCE, 0))
        sock.connect((server, PROBE_PORT))
        sock.settimeout(0.02)
        nxt = time.monotonic()
        while process.poll() is None or pending:
            now = time.monotonic()
            if process.poll() is None and now >= nxt:
                nonce = secrets.token_bytes(32)
                row = {"target": server, "sent_s": now - start, "rtt_ms": None}
                # ICMP destination errors during setup count as probe loss.
                try:
                    sock.send(nonce)
                except ConnectionRefusedError:
                    pass
                pending[nonce] = now, row
                samples.append(row)
                nxt = now + 0.1
            try:
                data = sock.recv(64)
            except (TimeoutError, ConnectionRefusedError):
                data = None
            if data in pending:
                sent, row = pending.pop(data)
                rtt = time.monotonic() - sent
                if rtt <= 1:
                    row["rtt_ms"] = rtt * 1000
            for nonce, (sent, _) in list(pending.items()):
                if now - sent >= 1:
                    del pending[nonce]
    return samples


def workload(mode, direction, server, device=None):
    start = time.monotonic()
    command = commands(mode, direction, server, device=device)
    upload_bytes = USB_BYTES if mode == "usb" else UPLOAD_BYTES
    payload = bytes(upload_bytes) if mode != "hybrid" and direction == "upload" else None
    with subprocess.Popen(command, stdin=subprocess.PIPE if payload else subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                series = pool.submit(udp_series, server, proc, start, device) if mode == "hybrid" else pool.submit(
                    ping_series, PHYSICAL_TARGETS, proc, start, device)
                try:
                    out, err = proc.communicate(payload, timeout=65)
                except BaseException:
                    proc.kill()
                    proc.wait()
                    raise
            if err:
                sys.stderr.write(err.decode(errors="replace"))
            try:
                document = json.loads(out)
            except ValueError:
                sys.stderr.write(out.decode(errors="replace"))
                raise
            if device and mode != "hybrid" and proc.returncode == 0 and document.get("local_ip") != SOURCE:
                raise RuntimeError(f"curl used source {document.get('local_ip')!r} instead of {SOURCE} on {device}")
            emit({"mode": mode, "direction": direction, "server": server, "returncode": proc.returncode,
                  "load": document, "samples": series.result()})
            if proc.returncode:
                sys.exit(proc.returncode)
        finally:
            if proc.poll() is None:
                proc.kill()


def main():
    global SOURCE, PING, PHYSICAL_TARGETS, PING_INTERVAL
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("ready", "preflight", "curl-ready", "resolve", "hybrid", "physical",
                                         "usb", "usb-probe", "echo"))
    parser.add_argument("direction", nargs="?")
    parser.add_argument("server", nargs="?")
    parser.add_argument("--source", type=ipaddress.IPv4Address)
    parser.add_argument("--gateway", type=ipaddress.IPv4Address, default="10.42.0.1")
    parser.add_argument("--router", type=ipaddress.IPv4Address)
    parser.add_argument("--bind-device", action="store_true")
    args = parser.parse_args()
    if args.source is not None:
        SOURCE = str(args.source)
        PING = (*PING[:-1], SOURCE)
    if args.router is not None:
        PHYSICAL_TARGETS = (str(args.router), PHYSICAL_TARGETS[1])
        PING_INTERVAL = 0.1
    if args.mode == "echo":
        # Only bound inside the emulated WAN. Limit replies to the probe size.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.bind((args.direction, PROBE_PORT))
            while True:
                pkt, peer = sock.recvfrom(64)
                if len(pkt) == 32:
                    sock.sendto(pkt, peer)
    elif args.mode in ("ready", "preflight"):
        device = lease_device(SOURCE) if args.bind_device else None
        gateway_rtt = ping(str(args.gateway), device)
        if gateway_rtt is None:
            raise RuntimeError("the phone did not receive an ICMP reply from the Wi-Fi gateway")
        result = {"python": sys.version.split()[0], "gateway_rtt_ms": gateway_rtt}
        if device:
            result["device"] = device
        if args.mode == "preflight":
            version = subprocess.check_output(["iperf3", "--version"], text=True, timeout=3).splitlines()[0]
            if not re.search(r"^iperf 3\.22\.1\b", version):
                raise RuntimeError(f"expected the testbed iperf3 3.22.1, got {version}")
            result["iperf3"] = version
        emit(result)
    elif args.mode in ("resolve", "curl-ready"):
        version = subprocess.check_output(["curl", "--version"], text=True, timeout=3).splitlines()[0]
        match = re.match(r"curl (\d+)\.(\d+)\.(\d+)", version)
        if not match or tuple(map(int, match.groups())) < (8, 4, 0):
            raise RuntimeError(f"curl 8.4 or later is required for the streamed download cap. Got {version}")
        result = {"curl": version}
        if args.mode == "resolve":
            results = socket.getaddrinfo(PUBLIC_HOST, 443, socket.AF_INET, socket.SOCK_STREAM)
            result["endpoint"] = results[0][4][0]
        emit(result)
    else:
        device = lease_device(SOURCE) if args.bind_device or args.mode in ("usb", "usb-probe") else None
        workload(args.mode, args.direction, args.server, device)


if __name__ == "__main__":
    main()
