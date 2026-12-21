"""Measure word times and 20 ms RMS in a verified release bundle."""
import subprocess
import sys
import json
from pathlib import Path
import recognize

pins = {
    'stories': ('066796f658faaaea5116a0c558737c51c9b1c4cd30ff3b19318bff3dc4594457', 181),
    'history': ('d47f0c0eb36b50b18a8f24e724f4e1ab764b6b0b438c70cb0a12496f208cecaa', 240),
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
last = min(count+1, int(first)+(12 if series in ('stories', 'parks') else 16 if series == 'history' else 40))
for n in range(int(first), last):
    row = rows[n]
    start = row["offset"]
    with recognize.fetch(row['file'], row['sha'], '--range', f"{start}-{start+row['size']-1}") as archive:
        ext = 'wav' if series == 'history' and n == 97 else 'mp3'
        data = recognize.measure(archive.read(f'audio/{n}.{ext}'), folder/f'{n}.bin',
                                 short_windows=(series in ('stories', 'parks')))
    print(n, data['duration'], len(data['tokens']), flush=True)
    (folder/f'{n}.json').write_text(json.dumps(dict(sha=row['sha'], **data), ensure_ascii=False))
