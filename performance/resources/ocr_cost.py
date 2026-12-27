"""Measure a local OCR worker without touching the clipboard."""
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import time

def measure(root, image, delay=1.6):
    worker = subprocess.Popen([str(root/'screen-ocr'), '--wait-for-image', '--json'],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        time.sleep(delay)
        status = Path(f'/proc/{worker.pid}/status').read_text().splitlines()
        rss = int(next(s.split()[1] for s in status if s.startswith('VmRSS:')))
        start = time.monotonic()
        if image:
            with image.open('rb') as source:
                w, h = struct.unpack('>II', source.read(24)[16:])
            worker.stdin.write((json.dumps([str(image), 0, 0, w, h])+'\n').encode())
        worker.stdin.close()
        response = worker.stdout.read()
        _, status, usage = os.wait4(worker.pid, 0)
        worker.returncode = os.waitstatus_to_exitcode(status)
        if worker.returncode:
            raise RuntimeError(worker.returncode)
        return dict(sample=image.name if image else 'cancel', wait_kib=rss,
                    peak_kib=usage.ru_maxrss, cpu=usage.ru_utime+usage.ru_stime,
                    elapsed=time.monotonic()-start, result=json.loads(response) if response else {})
    finally:
        if worker.returncode is None:
            worker.kill()
            worker.wait()

if __name__ == '__main__':
    root = Path(sys.argv[1]).resolve()
    for image in [None, *sorted((root/'samples').glob('*.png'))]:
        print(json.dumps(measure(root, image)), flush=True)
