"""Remeasure every released interval against the English tokens and 20 ms RMS frames."""
import json
import lzma
import sys
from pathlib import Path
from zipfile import ZipFile
import numpy as np
from edition import prepare, digest
from timing import timing


def verify(series, folder):
    pin = json.loads(Path(__file__).with_name('pins.json').read_text())[series]
    assert digest(Path('original.zip')) == pin['original']
    assert digest(Path('catalog.zip')) == pin['catalog']
    patch = Path(series+'.patch.xz')
    assert digest(patch) == pin['patch']
    entries = json.loads(lzma.decompress(patch.read_bytes()))
    with ZipFile('catalog.zip') as archive:
        rows = json.loads(archive.read(series+'-files.json'))
    with ZipFile('original.zip') as src, ZipFile('texts.zip') as dst:
        assert len(entries) == len(dst.namelist()) == pin['count']
        total = 0
        for i,(changes,times,overrides) in enumerate(entries,1):
            name = f'{i}.json'
            page = prepare(json.loads(src.read(name)), changes)
            speech = json.loads((folder/name).read_bytes())
            assert speech['sha'] == rows[i]['sha']
            levels = np.fromfile(folder/f'{i}.bin', 'u1')
            timing(page,speech,levels,{int(k):v for k,v in overrides.items()})
            assert page == json.loads(dst.read(name)), i
            total += len(page['cues'])
        print(series, len(entries), total)


if __name__ == '__main__':
    verify(sys.argv[1], Path(sys.argv[2]))
