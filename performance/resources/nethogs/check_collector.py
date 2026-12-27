"""Run the real HyprTrack worker and a local NetHogs build in private namespaces."""
from pathlib import Path
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from unittest import mock


def trial(network, binary, database):
    network.initialize(database)
    stop = threading.Event()
    interfaces = ["lo", "wired"]
    start_process = subprocess.Popen
    helpers = []
    failures = []

    def launch(args, **options):
        if args != [str(binary), "-t", "-v", "2", "-d", "1", "-C", *interfaces]:
            raise ValueError("Unexpected collector command")
        # The fixture has only loopback. NetHogs requires -a to include it.
        child = start_process([args[0], "-a", *args[1:]], **options)
        helpers.append((child, time.monotonic()))
        return child

    def run():
        try:
            network.run_network_worker(database, stop)
        except Exception as error:
            failures.append(error)

    def wait_for(condition, seconds=8):
        deadline = time.monotonic() + seconds
        while not condition():
            if failures:
                raise failures[0]
            if time.monotonic() > deadline:
                raise TimeoutError("Collector did not reach the expected state")
            time.sleep(0.02)

    with (
        socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as tx,
        socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as rx,
        mock.patch.object(network, "CAPTURE_PATH", binary),
        mock.patch.object(network, "physical_interfaces", side_effect=lambda: interfaces.copy()),
        mock.patch.object(network.LinkWatch, "needs_scan", return_value=True),
        mock.patch.object(network.subprocess, "Popen", side_effect=launch),
        mock.patch.object(network, "FLUSH_SECONDS", 0.5),
        sqlite3.connect(database) as db,
    ):
        def recording():
            return db.execute("SELECT 1 FROM network_status WHERE state='recording'").fetchone()

        def totals():
            return db.execute("SELECT SUM(rx_bytes), SUM(tx_bytes) FROM network_samples").fetchone()

        rx.bind(("127.0.0.1", 0))
        tx.connect(rx.getsockname())
        rx.connect(tx.getsockname())
        rx.settimeout(2)
        worker = threading.Thread(target=run, daemon=True)
        worker.start()
        try:
            wait_for(recording)
            payload = b"x" * 800
            sent = 0
            for count in (16384, 17):
                for index in range(count):
                    tx.send(payload)
                    if rx.recv(999) != payload:
                        raise ValueError("Payload mismatch")
                    if index % 32 == 0:
                        time.sleep(0.001)
                sent += count * (len(payload) + 42)
                wait_for(lambda: totals() == (0, sent))
                if len(helpers) == 1:
                    changed = time.monotonic()
                    interfaces.remove("wired")
                    wait_for(lambda: len(helpers) == 2, seconds=3)
                    if helpers[0][0].poll() is None:
                        raise RuntimeError("Overlapping helpers")
                    print("Seconds to relaunch", round(helpers[1][1] - changed, 3))
                    wait_for(recording)
        finally:
            stop.set()
            worker.join(10)
        if failures:
            raise failures[0]
        if worker.is_alive() or len(helpers) != 2 or any(p.poll() is None for p, _ in helpers):
            raise RuntimeError("Unexpected capture lifetime")
        if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise RuntimeError("SQLite integrity check failed")
        if totals() != (0, sent) or db.execute("SELECT 1 FROM network_samples WHERE scope='unknown'").fetchone():
            raise ValueError("Unexpected final attribution")
        print("Verified received and sent bytes", totals())


if __name__ == "__main__":
    if os.getpid() != 1 or socket.if_nameindex() != [(1, "lo")]:
        sys.exit("Run with unshare -Urnpf --mount-proc inside a private network namespace")
    subprocess.run(["ip", "link", "set", "lo", "up"], check=True)
    sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
    import hyprtrack_network
    with tempfile.TemporaryDirectory() as temp:
        trial(hyprtrack_network, Path(sys.argv[2]).resolve(), Path(temp) / "test.db")
