"""Compare two ocr_cost.py JSONL runs in the same sample order."""
import json
from statistics import median
import sys
from pathlib import Path

def read(path):
    rows = [json.loads(line) for line in Path(path).read_text().splitlines()]
    assert rows[0]['sample'] == 'cancel' and not rows[0]['result']
    return rows[1:]

before, after = map(read, sys.argv[1:])
assert len(before) == len(after) > 0
deltas = []
for a,b in zip(before,after):
    assert a['sample'] == b['sample']
    for key in ('text','texts','boxes','preprocessing'):
        assert a['result'][key] == b['result'][key], (key, a['sample'])
    deltas.extend(abs(x-y) for x,y in zip(a['result']['scores'], b['result']['scores'], strict=True))
print('matching samples',len(before),'max score difference',max(deltas,default=0))
for key in ('cpu','peak_kib','elapsed','wait_kib'):
    print(key,*(median(r[key] for r in rows) for rows in (before,after)))
