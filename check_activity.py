"""Compare two local HyprTrack monitor files with synthetic events and temporary DBs."""
import argparse
import hashlib
import json
from pathlib import Path
import runpy
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time


def counters():
    status = Path("/proc/self/status").read_text().splitlines()
    anon = int(next(row.split()[1] for row in status if row.startswith("RssAnon:")))
    stats = {k: int(v) for k, v in (row.split(":") for row in Path("/proc/self/io").read_text().splitlines())}
    return anon, stats["syscr"], stats["syscw"]


def measure(script, checkpoint_every):
    tracker_type = runpy.run_path(str(script))["ActivityTracker"]
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "fixture.sqlite"
        options = {"cache_writes": True} if "cache_writes" in tracker_type.__init__.__code__.co_varnames else {}
        tracker = tracker_type(path, **options)
        db = sqlite3.connect(path)
        try:
            with db:
                db.execute("CREATE INDEX IF NOT EXISTS activity_samples_by_start ON activity_samples(sampled_at)")
                db.executemany(
                    "INSERT INTO activity_samples (sampled_at, app_class, window_title, window_full, ended_at) "
                    "VALUES (?, 'kitty', 'Terminal', ?, '2026-12-25T10:00:00+05:30')",
                    ((f"2026-12-{i%24+1:02d}T{i%22:02d}:00:00+05:30", "test" * 23) for i in range(25000)),
                )
        finally:
            db.close()

        _, reads, writes = counters()
        start = time.process_time()
        for i in range(1000):
            stamp = f"2026-12-26T10:{i//60:02d}:{i%60:02d}+05:30"
            tracker.observe(("kitty", f"window{i%50}"), stamp, address=f"{i%50+1:x}")
            if i % checkpoint_every == 0:
                tracker.checkpoint(stamp)
        tracker.close("2026-12-26T10:16:40+05:30")
        cpu_ms = (time.process_time() - start) * 1000
        anon, end_reads, end_writes = counters()

        db = sqlite3.connect(path)
        try:
            rows = db.execute("SELECT * FROM activity_samples WHERE id > 25000 ORDER BY id").fetchall()
            assert len(rows) == 1000
            fingerprint = hashlib.sha256(json.dumps(rows).encode()).hexdigest()
        finally:
            db.close()
        return dict(cpu_ms=cpu_ms, anon_kib=anon, reads=end_reads - reads, writes=end_writes - writes,
                    fingerprint=fingerprint)


def compare(before, after):
    for interval in (20, 1):
        results = [[], []]
        fingerprints = set()
        for iteration in range(7):
            for index in (iteration % 2, 1 - iteration % 2):
                result = json.loads(subprocess.check_output([
                    sys.executable, __file__, before, after, "--worker", str(index), str(interval)
                ]))
                fingerprints.add(result.pop("fingerprint"))
                results[index].append(result)
        if len(fingerprints) != 1:
            raise RuntimeError("Activity intervals did not match")
        print("Window changes per checkpoint", interval)
        for label, samples in zip(("before", "after"), results):
            print(label, {k: round(statistics.median(s[k] for s in samples), 2) for k in samples[0]}, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("--worker", nargs=2, type=int, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        index, interval = args.worker
        print(json.dumps(measure((args.before, args.after)[index], interval)))
    else:
        compare(args.before, args.after)
