"""Remeasure every released interval against the English tokens and 20 ms RMS frames."""
import csv
import re
import json
import lzma
import sys
from pathlib import Path
from zipfile import ZipFile
import numpy as np
from edition import prepare, digest, strings
from timing import timing


def check_edits(page, changes, report):
    """Count every final RU replacement, including late dialogue fixes before cue splits."""
    edited = formatting = 0
    def normalized(s):
        return re.sub(r"\W", "", s.lower().replace("ё", "е"))

    for i, (_, original) in enumerate(strings(page)):
        if str(i) in changes:
            left, right, text = changes[str(i)]
            result = original[:left] + text + original[len(original)-right:]
            if original != result:
                edited += 1
                formatting += normalized(original) == normalized(result)
    expected = (int(report["edited_ru"]), int(report["format_or_yo_only"]))
    assert (edited, formatting) == expected, (report["episode"], edited, formatting, expected)


def verify(series, folder):
    pin = json.loads(Path(__file__).with_name('pins.json').read_text())[series]
    assert digest(Path('original.zip')) == pin['original']
    assert digest(Path('catalog.zip')) == pin['catalog']
    patch = Path(series+'.patch.xz')
    assert digest(patch) == pin['patch']
    entries = json.loads(lzma.decompress(patch.read_bytes()))
    if series == 'history':
        with Path(__file__).with_name('history.csv').open(encoding="utf-8") as table:
            report = {int(r["episode"]): r for r in csv.DictReader(table)}
        assert len(report) == pin['count']
    with ZipFile('catalog.zip') as archive:
        rows = json.loads(archive.read(series+'-files.json'))
    with ZipFile('original.zip') as src, ZipFile('texts.zip') as dst:
        assert len(entries) == len(dst.namelist()) == pin['count']
        total = 0
        for i,(changes,times,overrides) in enumerate(entries,1):
            name = f'{i}.json'
            page = json.loads(src.read(name))
            if series == 'history':
                check_edits(page, changes, report[i])
            page = prepare(page, changes)
            speech = json.loads((folder/name).read_bytes())
            assert speech['sha'] == rows[i]['sha']
            levels = np.fromfile(folder/f'{i}.bin', 'u1')
            timing(page,speech,levels,{int(k):v for k,v in overrides.items()})
            assert page == json.loads(dst.read(name)), i
            total += len(page['cues'])
        print(series, len(entries), total)


if __name__ == '__main__':
    verify(sys.argv[1], Path(sys.argv[2]))
