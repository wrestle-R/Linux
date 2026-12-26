"""Run the fallback on a folder with spaces and verify cache hits."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

root = Path(__file__).resolve().parent
script = root/'shell/scripts/thumbnails/generate-thumbnails-magick.sh'
with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp)/"a folder's images"
    folder.mkdir()
    for sample in (root.parents[1]/'screen-ocr/samples').glob('*.png'):
        shutil.copy(sample, folder)
    def run():
        subprocess.run([script, '--size', 'normal', '-d', folder],
                       env=dict(os.environ, HOME=tmp), check=True, timeout=30)
        return {f:f.stat().st_mtime_ns for f in Path(tmp).rglob('.cache/thumbnails/normal/*.png')}
    outputs = run()
    assert len(outputs) == len(list(folder.glob('*.png'))) > 0
    assert run() == outputs
    for file in outputs:
        dims = subprocess.check_output(['magick','identify','-format','%w %h',file])
        assert max(map(int,dims.split())) == 128
    print(len(outputs), 'thumbnails verified, no rewrites')
