"""Compare one connection per flush with one per capture on temporary databases."""
import contextlib
from pathlib import Path
import sqlite3
import statistics
import sys
import tempfile
import time


def trial(network, root, reuse, apps, journal):
    database = root / "trial.db"
    network.initialize(database)
    with contextlib.closing(sqlite3.connect(database)) as db:
        mode = db.execute("PRAGMA journal_mode=" + journal).fetchone()[0]
        if mode != journal:
            raise RuntimeError(f"Expected {journal}, got {mode}")

    pending = {(str(i), "fixture", "app"): [i + 1, i] for i in range(apps)}
    start = time.thread_time_ns()
    with contextlib.closing(network.CaptureWriter(database)) as writer:
        for second in range(100, 600, 5):
            network.write_samples(database, pending, second, second + 5,
                                  timeout=network.FLUSH_TIMEOUT, writer=writer if reuse else None)
    elapsed = (time.thread_time_ns() - start) / 1e6

    with contextlib.closing(sqlite3.connect(database)) as db:
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise RuntimeError("Database failed its integrity check")
        if db.execute("SELECT * FROM network_coverage").fetchall() != [(100, 600)]:
            raise RuntimeError("Expected continuous coverage")
        totals = db.execute("SELECT TOTAL(rx_bytes), TOTAL(tx_bytes) FROM network_samples").fetchone()
        if totals != (50 * apps * (apps + 1), 50 * apps * (apps - 1)):
            raise RuntimeError(f"Unexpected byte totals {totals}")
        return elapsed, list(db.iterdump())


def compare(network, apps, journal):
    timings = {False: [], True: []}
    for pair in range(7):
        previous = None
        for reuse in ((False, True) if pair % 2 == 0 else (True, False)):
            with tempfile.TemporaryDirectory() as directory:
                elapsed, dump = trial(network, Path(directory), reuse, apps, journal)
            if previous is not None and previous != dump:
                raise RuntimeError("Database contents differ")
            previous = dump
            timings[reuse].append(elapsed)
    before, after = timings[False], timings[True]
    wins = sum(a < b for b, a in zip(before, after))
    print(f"{journal}, {apps} apps, 100 writes, median CPU ms "
          f"{statistics.median(before):.2f} -> {statistics.median(after):.2f}, {wins}/7 faster")


if __name__ == "__main__":
    sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
    import hyprtrack_network

    for mode in ("delete", "wal"):
        for count in (0, 24):
            compare(hyprtrack_network, count, mode)
