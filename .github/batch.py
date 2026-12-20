"""Measure word times and 20 ms RMS in a verified release bundle."""
import subprocess
import sys
import io
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile
import recognize

pins = {
    'words': ('cf3c9ddfa3b9b353a5a619b6cdcc58b9c0c07aebbcf7ceff7b0b697501de5564', 669),
    'science': ('13460c9411bfecd345d902e2f492717311d08e29e0024a5b8032e9ef1f95e907', 2650),
    'parks': ('57d5ec4f4fee3efaa973ca0688f7c0ee1e73060ce9fe722c5262fc83d6613211', 48),
}
series, first = sys.argv[1].split('-')
digest, count = pins[series]
recognize.BASE = recognize.BASE.replace('stories-v1', series+'-v1')
with recognize.fetch('catalog.zip', digest) as z:
    rows = json.loads(z.read(series+'-files.json'))
folder = Path('output')/series
folder.mkdir(parents=True, exist_ok=True)
name = rows[int(first)]['file']
with io.BytesIO(subprocess.check_output(
        ['curl', '--retry', '5', '--retry-all-errors', '-fsSL', recognize.BASE+name])) as z:
    for n in range(int(first), min(count+1, int(first)+40)):
        row = rows[n]
        assert name == row['file']
        z.seek(row["offset"])
        raw = z.read(row["size"])
        assert hashlib.sha256(raw).hexdigest() == row['sha']
        with ZipFile(io.BytesIO(raw)) as archive:
            data = recognize.measure(archive.read(f'audio/{n}.mp3'), folder/f'{n}.bin')
        print(n, data['duration'], len(data['tokens']), flush=True)
        (folder/f'{n}.json').write_text(json.dumps(dict(sha=row['sha'], **data), ensure_ascii=False))
