"""Rebuild the edited edition without storing the transcripts or audio in Git."""
from hashlib import sha256
import json
import lzma
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED, ZipInfo

ORIGINAL = '53c6290ffcad90dde1fc8e2e853c2a5408aeac9f2a9651efd1b563cd9015accd'
PATCH = '30bc838fc5e6b12485c68f55c0e9d293cf493b4161eca1902e96e25f05b1e962'
EDITION = '7273492fe26006cd6ff4b8d816c204728beb7ece6e5f39c793ad27a3d929297a'


def apply(page, revision):
    title, paragraphs, timings = revision
    source = [p['copy'] for b in page['blocks'] for p in b.get('parts', [])]
    page['headlines'][1] = title
    page['blocks'], page['cues'] = [], []
    for index, row in enumerate(paragraphs):
        if isinstance(row, dict):
            page['blocks'].append(row)
            continue
        parts = []
        for cue, ref, *translation in row:
            # Unchanged phrases reuse a source sentence, edits replace only
            # the translation, and restored or rejoined sentences supply both.
            if isinstance(ref, int):
                en, ru = source[ref]
            else:
                en, ru = ref, None
            part = {'copy': [en, translation[0] if translation else ru]}
            assert all(part['copy'])
            if cue is None:
                part['unspoken'] = True
            else:
                assert cue == len(page['cues'])
                start, end = timings[cue]
                assert 0 <= start < end and (cue == 0 or start >= timings[cue-1][1])
                part['cue'] = cue
                page['cues'].append([start, end, index])
            parts.append(part)
        page['blocks'].append({'parts': parts})
    assert len(page['cues']) == len(timings) > 0
    return json.dumps(page, ensure_ascii=False).encode()


if __name__ == '__main__':
    assert sha256(Path('original.zip').read_bytes()).hexdigest() == ORIGINAL
    changes = Path('stories.patch.xz').read_bytes()
    assert sha256(changes).hexdigest() == PATCH
    revisions = json.loads(lzma.decompress(changes))
    digest = sha256()
    with ZipFile('original.zip') as src, ZipFile('texts.zip', 'w') as dst:
        for n in range(1, 182):
            name = f'{n}.json'
            raw = apply(json.loads(src.read(name)), revisions[str(n)])
            digest.update(raw)
            dst.writestr(ZipInfo(name), raw, ZIP_DEFLATED)
    assert digest.hexdigest() == EDITION
    print('Verified all 181 episodes', sha256(Path('texts.zip').read_bytes()).hexdigest())
