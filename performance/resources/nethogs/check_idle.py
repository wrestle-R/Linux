"""Time quiet HyprTrack captures in fresh Linux PID and network namespaces."""
import json
import os
from pathlib import Path
import resource
import socket
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
from unittest import mock


def helper_sample(pid):
    root = Path("/proc", str(pid))
    cpu = int((root / "schedstat").read_text().split()[0]) / 1e6
    switches = next(int(row.split()[1]) for row in (root / "status").read_text().splitlines()
                    if row.startswith("voluntary_ctxt_switches:"))
    return cpu, switches


def trial(network, binary, root, count):
    # Model one active physical adapter with the isolated loopback device.
    for name in ("lo", "eth0", "wlan0", "veth0"):
        (root / name).mkdir()
        if name != "veth0":
            (root / name / "device").mkdir()
            (root / name / "operstate").write_text("up" if name == "lo" else "down")
    db = root / "test.db"
    network.initialize(db)
    launch = subprocess.Popen
    physical = network.physical_interfaces
    finish = network.TraceAccumulator.finish_frame
    needs_scan = network.LinkWatch.needs_scan
    write = network.write_samples
    helper = None
    frames = 0
    metrics = {}

    def start(args, **kwargs):
        nonlocal helper
        if args != [str(binary), "-t", "-v", "2", "-d", "1", "-C", "lo"]:
            raise ValueError("Unexpected helper arguments")
        helper = launch([args[0], "-a", *args[1:]], **kwargs)
        return helper

    def timed(key, fn, *args, **kwargs):
        before = time.thread_time_ns()
        result = fn(*args, **kwargs)
        elapsed = (time.thread_time_ns() - before) / 1e6
        metrics[key] = metrics.get(key, 0) + elapsed
        metrics[key + "_calls"] = metrics.get(key + "_calls", 0) + 1
        return result

    def finished(accumulator):
        nonlocal frames
        finish(accumulator)
        frames += 1

    def snapshot():
        cpu, switches = helper_sample(helper.pid)
        return dict(helper_ms=cpu, helper_switches=switches,
                    collector_ms=time.thread_time_ns() / 1e6,
                    collector_switches=resource.getrusage(resource.RUSAGE_THREAD).ru_nvcsw,
                    seconds=time.monotonic())

    class Stop:
        initial = None

        def is_set(self):
            # Wait for the second refresh marker to exclude setup.
            if frames == 1 and self.initial is None:
                self.initial = snapshot()
                metrics.clear()
            if frames < count + 1:
                return False
            final = snapshot()
            metrics.update({k: final[k] - v for k, v in self.initial.items()})
            return True

    with (
        mock.patch.object(network, "CAPTURE_PATH", binary),
        mock.patch.object(network.subprocess, "Popen", start),
        mock.patch.object(network, "physical_interfaces", lambda: timed("scan", physical, root)),
        mock.patch.object(network.LinkWatch, "needs_scan", lambda *a: timed("link", needs_scan, *a)),
        mock.patch.object(network, "write_samples", lambda *a, **kw: timed("db", write, *a, **kw)),
        mock.patch.object(network.TraceAccumulator, "finish_frame", finished),
    ):
        network.capture(db, Stop(), ["lo"], lambda: None)
    if frames != count + 1 or abs(metrics["seconds"] - count) > 1:
        raise RuntimeError("Unexpected report cadence")
    with sqlite3.connect(db) as conn:
        if conn.execute("SELECT COUNT(*) FROM network_samples").fetchone() != (0,):
            raise RuntimeError("Unexpected traffic")
        coverage = conn.execute("SELECT ended_at - started_at FROM network_coverage").fetchall()
        if len(coverage) != 1 or coverage[0][0] < count:
            raise RuntimeError("Expected continuous coverage")
    metrics.setdefault("scan_calls", 0)
    metrics.setdefault("scan", 0)
    print(json.dumps(metrics))


def compare(collector, before, after, count):
    samples = {before: [], after: []}
    for pair in range(5):
        for binary in ((before, after) if pair % 2 == 0 else (after, before)):
            output = subprocess.check_output([
                "unshare", "-Urnpf", "--mount-proc", sys.executable, __file__,
                "trial", collector, binary, str(count),
            ], timeout=count + 12)
            measurement = json.loads(output)
            print(pair + 1, binary, measurement, flush=True)
            samples[binary].append(measurement)
    for binary, rows in samples.items():
        print("median", binary, {key: round(statistics.median(row[key] for row in rows), 3)
                                 for key in rows[0]})


if __name__ == "__main__":
    if sys.argv[1] == "trial":
        if os.getpid() != 1 or socket.if_nameindex() != [(1, "lo")]:
            sys.exit("Expected private namespaces")
        subprocess.run(["ip", "link", "set", "lo", "up"], check=True)
        sys.path.insert(0, str(Path(sys.argv[2]).resolve()))
        import hyprtrack_network
        with tempfile.TemporaryDirectory() as directory:
            trial(hyprtrack_network, Path(sys.argv[3]).resolve(), Path(directory), int(sys.argv[4]))
    else:
        compare(*sys.argv[1:4], count=32)
