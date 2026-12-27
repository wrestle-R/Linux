"""Compare CPU per report, rejecting even a one-byte difference in output."""
import os
import statistics
import subprocess
import sys
import tempfile


def sample(binary, rows, reports):
    with tempfile.TemporaryFile() as output:
        with subprocess.Popen([binary, str(rows), str(reports)], stdout=output) as p:
            _, status, usage = os.wait4(p.pid, 0)
            p.returncode = os.waitstatus_to_exitcode(status)
            if p.returncode:
                raise RuntimeError(f"{binary} failed")
        output.seek(0)
        result = output.read()
    if result.count(b"Refreshing:\n") != reports or result.count(b"\t") != 2 * rows * reports:
        raise RuntimeError("Missing processes or refreshes")
    return result, (usage.ru_utime + usage.ru_stime) * 1000 / reports


def compare(before, after):
    for rows, count in [(24, 40), (1300, 10), (4096, 4)]:
        times = {before: [], after: []}
        for pair in range(7):
            order = [before, after] if pair % 2 == 0 else [after, before]
            reference = None
            for binary in order:
                data, elapsed = sample(binary, rows, count)
                if reference is not None and reference != data:
                    raise RuntimeError("Report mismatch")
                reference = data
                times[binary].append(elapsed)
        print(rows, {k: round(statistics.median(v), 3) for k, v in times.items()}, flush=True)


if __name__ == "__main__":
    compare(*sys.argv[1:])
