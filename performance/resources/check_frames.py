"""Replay synthetic NetHogs frames in two local copies of hyprtrack_network.py.

Each measurement runs in a new process, without packet capture or database access.
"""
import importlib.util
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
from threading import Event
import time
from types import SimpleNamespace


def anonymous_kib():
    rows = Path("/proc/self/smaps_rollup").read_text().splitlines()
    return int(next(row.split()[1] for row in rows if row.startswith("Pss_Anon:")))


def measure(path, count, step, chunk):
    spec = importlib.util.spec_from_file_location("network", path)
    network = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(network)
    frames = 50 if count < 2000 else 12

    def report(offset):
        return b"Refreshing:\n" + b"".join(
            (f"/usr/lib/application-{i%35}/long-path/application-runner/{100+i}/1000"
             f"\t{2345*i + (offset if i%step == 0 else 0)}\t{3456*i}\n").encode()
            for i in range(count)
        )

    # Alternating offsets exercise unchanged rows and resets. Only increases count.
    inputs = [report(0), report(1)]

    def payloads():
        for index in range(frames):
            block = inputs[index % 2]
            for start in range(0, len(block), chunk):
                yield block[start:start + chunk]
        yield b"Refreshing:\n"
        yield b""

    class Selector:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def register(self, *args):
            pass

        def select(self, timeout):
            return [(key, None)]

    key = SimpleNamespace(fd=-1)
    chunks = payloads()
    process = SimpleNamespace(stdout=None, poll=lambda: 0, wait=lambda timeout: None)
    network.subprocess = SimpleNamespace(Popen=lambda *a, **kw: process, PIPE=0, DEVNULL=0)
    network.selectors = SimpleNamespace(DefaultSelector=Selector, EVENT_READ=1)
    network.os = SimpleNamespace(read=lambda *_: next(chunks), path=os.path)
    network.LinkWatch = lambda: SimpleNamespace(close=lambda: None, needs_scan=lambda now: False)
    network.FLUSH_SECONDS = 3600
    result = {}

    def save(db, pending, *args, **kwargs):
        result["totals"] = tuple(map(sum, zip(*pending.values())))
        result["memory"] = anonymous_kib()

    network.write_samples = save
    baseline = anonymous_kib()
    start = time.process_time()
    try:
        network.capture(None, Event(), ["lo"], lambda: None)
    except OSError as error:
        if "NetHogs stopped" not in str(error):
            raise
    elapsed = time.process_time() - start
    expected_rx = sum(3456*i for i in range(count))
    expected_tx = sum(2345*i for i in range(count)) + frames//2 * len(range(0, count, step))
    if result.get("totals") != (expected_rx, expected_tx):
        raise ValueError("Network totals changed")
    return elapsed * 1000 / frames, result["memory"] - baseline


def compare(paths):
    for count, step, chunk in [(1300, 200, 8192), (12000, 200, 65536),
                               (4096, 1, 8192), (1300, 200, 65536)]:
        groups = [[], []]
        for trial in range(7):
            for index in (trial % 2, 1 - trial % 2):
                command = [sys.executable, __file__, "--run", paths[index],
                           str(count), str(step), str(chunk)]
                groups[index].append(json.loads(subprocess.check_output(command, timeout=30)))
        medians = [list(map(statistics.median, zip(*rows))) for rows in groups]
        print(json.dumps(dict(rows=count, change_every=step, read_bytes=chunk,
                              cpu_ms_and_anon_kib=medians)), flush=True)


if __name__ == "__main__":
    if len(sys.argv) == 6 and sys.argv[1] == "--run":
        print(json.dumps(measure(sys.argv[2], *map(int, sys.argv[3:]))))
    elif len(sys.argv) == 3:
        compare(sys.argv[1:])
    else:
        raise SystemExit("Usage: python3 check_frames.py BEFORE.py AFTER.py")
