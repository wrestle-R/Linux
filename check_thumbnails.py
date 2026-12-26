"""Exercise the wallpaper fallback without using desktop images or caches."""
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
from urllib.parse import quote

root = Path(__file__).resolve().parent
script = root / 'shell/scripts/thumbnails/generate-thumbnails-magick.sh'


def check(tmp):
    folder = tmp / "a folder's images!"
    folder.mkdir()
    cache = tmp / 'separate cache'
    env = dict(os.environ, HOME=str(tmp), XDG_CACHE_HOME=str(cache))
    samples = list((root.parents[1] / 'screen-ocr/samples').glob('*.png'))
    if not samples:
        # The resources repository can also run this check on its own.
        sample = tmp / 'image.png'
        subprocess.run(['magick', '-size', '300x125', 'xc:blue', sample], check=True)
        samples = [sample]
    names = ['café 折纸.png', '(a)*+ #.png', '💡.png', '-leading.png', 'two\nlines.png']
    for source in samples:
        (folder / source.name).write_bytes(source.read_bytes())
    for name in names:
        (folder / name).write_bytes(samples[0].read_bytes())
    (folder / 'alias.png').symlink_to(samples[0])
    sources = list(folder.iterdir())
    (folder / 'nested').mkdir()
    (folder / '.hidden.png').write_bytes(samples[0].read_bytes())
    (folder / 'movie.GIF').touch()

    def output(source, size='normal'):
        uri = "file://" + quote(str(source), safe="/!~*'()")
        key = hashlib.md5(uri.encode(), usedforsecurity=False).hexdigest()
        return cache / 'thumbnails' / size / (key + '.png')

    def run(*args, code=0):
        result = subprocess.run([script, *args], cwd=tmp, env=env,
                                capture_output=True, timeout=30)
        assert result.returncode == code, (result.returncode, result.stderr)
        return {p: p.stat().st_mtime_ns for p in cache.rglob('*') if p.is_file()}

    outputs = run('--size', 'normal', '-d', str(folder) + '/')
    assert set(outputs) == {output(source) for source in sources}
    assert run('--directory', folder.name) == outputs
    for file in outputs:
        dims = subprocess.check_output(['magick', 'identify', '-format', '%w %h', file])
        assert max(map(int, dims.split())) == 128
    single = sources[0]
    assert set(run('--file', single, '-s', 'large')) == {*outputs, output(single, 'large')}
    broken = folder / 'corrupt.png'
    broken.write_bytes(b'broken')
    retry = folder / 'valid.png'
    retry.write_bytes(single.read_bytes())
    result = run('-d', folder, code=1)
    assert set(result) == {*outputs, output(single, 'large'), output(retry)}
    broken.write_bytes(single.read_bytes())
    assert set(run('-f', broken)) == {*result, output(broken)}
    run('-d', tmp / 'missing', code=2)
    assert not (tmp / '.cache/thumbnails').exists()
    print(len(outputs), 'cache keys and sizes verified, including cache hits and recovery')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as directory:
        check(Path(directory))
