"""Publish the exact bilingual pages without audio and images for offline readers."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

series = os.environ['SERIES']
repo = os.environ['GITHUB_REPOSITORY']
tag = series + '-v1'
release = json.loads(subprocess.check_output(['gh', 'api', f'repos/{repo}/releases/tags/{tag}']))
assets = {a['name']: a for a in release['assets']}


def fetch(name, folder):
    item = assets[name]
    target = Path(folder) / name
    subprocess.run(['curl', '-fsSL', '--retry', '4', '-o', target, item['browser_download_url']], check=True)
    with target.open('rb') as stream:
        import hashlib
        assert 'sha256:' + hashlib.file_digest(stream, 'sha256').hexdigest() == item['digest']
    return target


with ZipFile(fetch('catalog.zip', '.')) as catalog:
    files = json.loads(catalog.read(series + '-files.json'))
    rows = json.loads(catalog.read(series + '.json'))
assert len(rows) + 1 == len(files)


def unpack(name):
    with TemporaryDirectory() as work:
        result = []
        with fetch(name, work).open('rb') as stream:
            for n, meta in enumerate(files):
                if meta['file'] != name:
                    continue
                stream.seek(meta['offset'])
                data = stream.read(meta['size'])
                assert sha256(data).hexdigest() == meta['sha']
                with ZipFile(BytesIO(data)) as package:
                    raw = package.read('story.json')
                page = json.loads(raw)
                row = rows[n - 1]
                assert page['episode'] == n == row['number']
                assert page['headlines'] == [row['titleEn'], row['titleRu']]
                assert page['blocks'] and page['cues']
                result.append((n, raw))
        print(name, len(result), flush=True)
        return result


with ThreadPoolExecutor(max_workers=4) as pool, ZipFile('texts.zip', 'w') as archive:
    count = 0
    for part in pool.map(unpack, sorted({entry['file'] for entry in files[1:]})):
        for n, data in part:
            count += 1
            assert n == count
            archive.writestr(ZipInfo(f'{n}.json'), data, ZIP_DEFLATED)
assert count == len(rows)
digest = 'sha256:' + sha256(Path('texts.zip').read_bytes()).hexdigest()
if 'texts.zip' in assets:
    assert assets['texts.zip']['digest'] == digest
else:
    url = f"https://uploads.github.com/repos/{repo}/releases/{release['id']}/assets?name=texts.zip"
    info = json.loads(subprocess.check_output(['gh', 'api', url, '-X', 'POST', '--input', 'texts.zip',
                                               '-H', 'Content-Type: application/zip']))
    assert info['digest'] == digest
print(series, count, digest)
