"""Verify every boundary against independent extracts of the MP3 collections."""
import argparse
import csv
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from align import align


def verify(edition, catalog, measurements):
    with Path(__file__).with_name('audit.csv').open() as audit:
        rows = list(csv.DictReader(audit))
    assert len(rows) == 181
    with ZipFile(catalog) as original, ZipFile(edition) as revised:
        files = json.loads(original.read('stories-files.json'))
        for n, row in enumerate(rows, 1):
            page = json.loads(revised.read(f'{n}.json'))
            audio = json.loads((measurements / 'words' / f'{n}.json').read_bytes())
            levels = np.fromfile(measurements / 'levels' / f'{n}.bin', 'u1')
            assert page['episode'] == n == int(row['episode'])
            assert files[n]['sha'] == audio['sha']
            expected = page['cues']
            matches, total = align(page, audio, levels, [])
            assert total == int(row['words']) and matches == int(row['matched']), n
            assert len(expected) == int(row['spoken']) and expected == page['cues'], n
    print('Verified 181 episodes and', sum(int(r['spoken']) for r in rows), 'speech intervals')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('edition', type=Path)
    parser.add_argument('catalog', type=Path)
    parser.add_argument('measurements', type=Path)
    args = parser.parse_args()
    verify(args.edition, args.catalog, args.measurements)
