"""Compare synthetic captures in a disposable Linux PID and network namespace."""
import json
import os
from pathlib import Path
import socket
import statistics
import subprocess
import sys
import time


def run(binary, verbose):
    if os.getpid() != 1 or socket.if_nameindex() != [(1, "lo")]:
        raise RuntimeError("Expected an isolated PID and network namespace")
    subprocess.run(["ip", "link", "set", "lo", "up"], check=True)
    # Simulate many open files, sockets and a process with a long argument.
    for _ in range(12000):
        os.open(os.devnull, os.O_RDONLY)
    clients = [socket.socket(socket.AF_UNIX) for _ in range(2000)]
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen()
    args = [binary, "-t", "-a", "-v", "2", "-d", "1", "-c", "7", "-C"]
    if verbose:
        args.append("-l")
    with subprocess.Popen([*args, "lo"], stdout=subprocess.PIPE, text=True) as proc:
        root = Path("/proc", str(proc.pid))

        def cpu():
            return int((root / "schedstat").read_text().split()[0])

        def memory():
            return next(int(l.split()[1]) for l in (root / "status").read_text().splitlines()
                        if l.startswith("RssAnon:"))

        try:
            for line in proc.stdout:
                if line.strip() == "Refreshing:":
                    break
            else:
                raise RuntimeError("No report")
            packet = b"x" * 8192
            start = time.monotonic()
            samples = [cpu()]
            for i in range(16):
                client = socket.create_connection(server.getsockname())
                peer, _ = server.accept()
                clients.extend([client, peer])
                client.sendall(packet)
                if peer.recv(len(packet), socket.MSG_WAITALL) != packet:
                    raise ValueError("Dropped payload")
                for j in range(5):
                    time.sleep(max(0, start + (i * 5 + j + 1) / 20 - time.monotonic()))
                    samples.append(cpu())
            anon = memory()
            output, _ = proc.communicate(timeout=6)
        finally:
            if proc.poll() is None:
                proc.kill()
    reports = output.split("Refreshing:")
    if proc.returncode or len(reports) != 7:
        raise ValueError("Incomplete reports")
    rows = [line.split("\t") for line in reports[-1].splitlines() if "\t" in line]
    owner = [r for r in rows if r[0].endswith("/1/0")]
    if len(owner) != 1 or ("fixture-" in owner[0][0]) != verbose:
        raise ValueError("Unexpected owner or argument visibility")
    if sum(int(v) for v in owner[0][1:]) < len(packet) * 16:
        raise ValueError("Missing traffic")
    if any(int(v) for row in rows if row not in owner for v in row[1:]):
        raise ValueError("Unexpected attribution")
    print(json.dumps(dict(build=Path(binary).name, cpu_ms=(samples[-1]-samples[0])/1e6,
                          peak_ms=max(b-a for a,b in zip(samples, samples[10:]))/1e6,
                          anon_kib=anon, totals=owner[0][1:])))


def sample(binary, mode):
    output = subprocess.check_output([
        "unshare", "-Urnpf", "--mount-proc", sys.executable, __file__, binary, mode,
        "fixture-" + "a" * 1024,
    ], timeout=18)
    return json.loads(output)


def compare(before, after):
    results = {before: [], after: []}
    for pair in range(6):
        mode = "-l" if pair == 5 else ""
        order = (after, before) if pair % 2 else (before, after)
        first, second = (sample(binary, mode) for binary in order)
        if first["totals"] != second["totals"]:
            raise ValueError(f"Byte totals differ in pair {pair + 1}")
        if not mode:
            results[order[0]].append(first)
            results[order[1]].append(second)
        print(pair + 1, first, second, flush=True)
    for name, rows in results.items():
        print(name, {key: statistics.median(row[key] for row in rows)
                     for key in ("cpu_ms", "peak_ms", "anon_kib")})


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[3].startswith("fixture-"):
        run(sys.argv[1], sys.argv[2] == "-l")
    else:
        compare(*sys.argv[1:])
