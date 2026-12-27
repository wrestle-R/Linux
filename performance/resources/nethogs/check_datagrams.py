"""Validate per-process trace totals with connected IPv4 and IPv6 UDP sockets."""
import json
import os
from pathlib import Path
import socket
import statistics
import subprocess
import sys
import time


def capture(binary, family, count, exact):
    if os.getpid() != 1 or socket.if_nameindex() != [(1, "lo")]:
        raise RuntimeError("Expected a private PID and network namespace")
    subprocess.run(["ip", "link", "set", "lo", "up"], check=True)
    domain, host, overhead = ((socket.AF_INET, "127.0.0.1", 42) if family == "4"
                              else (socket.AF_INET6, "::1", 62))
    with socket.socket(domain, socket.SOCK_DGRAM) as tx, socket.socket(domain, socket.SOCK_DGRAM) as rx:
        rx.bind((host, 0))
        tx.connect(rx.getsockname())
        rx.connect(tx.getsockname())
        rx.settimeout(1)
        args = [binary, "-a", "-t", "-C", "-v", "2", "-c", "4", "lo"]
        with subprocess.Popen(args, stdout=subprocess.PIPE, text=True) as proc:
            try:
                for line in proc.stdout:
                    if line.strip() == "Refreshing:":
                        break
                else:
                    raise RuntimeError("No initial report")
                status = Path("/proc", str(proc.pid), "status")

                def anon():
                    return next(int(line.split()[1]) for line in status.read_text().splitlines()
                                if line.startswith("RssAnon:"))

                start = anon()
                payload = b"x" * 800
                for i in range(count):
                    tx.send(payload)
                    if rx.recv(900) != payload:
                        raise RuntimeError("Payload mismatch")
                    if i % 64 == 63:
                        time.sleep(0.003)
                time.sleep(0.25)
                end = anon()
                output = proc.communicate(timeout=7)[0].split("Refreshing:")
            finally:
                if proc.poll() is None:
                    proc.kill()
        if proc.returncode or len(output) != 4:
            raise RuntimeError("Missing refresh")
        totals = sorted((name.rsplit("/", 2)[-2], tx, rx)
                        for name, tx, rx in (line.split("\t") for line in output[-1].splitlines()
                                             if "\t" in line))
        expected = format(count * (len(payload) + overhead), "d" if exact else ".6g")
        if totals != [("0", "0", "0"), ("0", "0", "0"), ("1", expected, "0")]:
            raise RuntimeError(totals)
        print(json.dumps([family, count, totals, start, end, end-start]))


def replay(before, after):
    if os.getpid() != 1 or socket.if_nameindex() != [(1, "lo")]:
        raise RuntimeError("Expected a private PID and network namespace")
    for binary in (before, after):
        for mode in ("1", "2", "3"):
            for scenario in ("handoff", "unknown", "interactive"):
                subprocess.run([binary, scenario, mode], check=True, timeout=10)
        for mode in ("0", "4", "5"):
            subprocess.run([binary, "rate", mode], check=True, timeout=10)
    for protocol in ("tcp", "udp"):
        results = {before: [], after: []}
        for pair in range(7):
            for binary in ((before, after) if pair % 2 == 0 else (after, before)):
                output = subprocess.check_output([binary, protocol, "2"], timeout=15)
                cpu, memory = output.split()
                results[binary].append((float(cpu), int(memory)))
        for binary, rows in results.items():
            print(protocol, binary, "median CPU ms, additional anonymous KiB",
                  *map(statistics.median, zip(*rows)), flush=True)


def loopback(before, after):
    for family in ("4", "6"):
        results = {before: [], after: []}
        for pair in range(3):
            for binary in ((before, after) if pair % 2 == 0 else (after, before)):
                output = subprocess.check_output([
                    "unshare", "-Urnpf", "--mount-proc", sys.executable, __file__,
                    "capture", binary, family, "16384", "exact" if binary == after else "legacy",
                ], timeout=12)
                row = json.loads(output)
                print(binary, row, flush=True)
                results[binary].append(row[-1])
        for binary, rows in results.items():
            print("IPv" + family, binary, "median additional anonymous KiB",
                  statistics.median(rows), flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "capture":
        capture(sys.argv[2], sys.argv[3], int(sys.argv[4]), sys.argv[5] == "exact")
    elif sys.argv[1] == "loopback":
        loopback(*sys.argv[2:])
    elif sys.argv[1] == "replay":
        replay(*sys.argv[2:])
    else:
        sys.exit("Expected capture, loopback or replay")
