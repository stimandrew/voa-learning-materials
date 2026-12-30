"""Reproduce the offline editions from immutable v1 archives and pinned revisions."""
import hashlib
import json
import lzma
from pathlib import Path
import sys
from zipfile import ZipFile, ZIP_DEFLATED, ZipInfo


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def strings(doc):
    yield doc['headlines']
    for block in doc['blocks']:
        for key in ('note', 'caption', 'credit'):
            if block.get(key):
                yield block[key]
        for part in block.get('parts', []):
            yield part['copy']


def prepare(page, changes):
    """Apply string edits and keep the original cue numbers for the speech audit."""
    for i, pair in enumerate(strings(page)):
        edit = changes.get(str(i))
        if edit is None:
            continue
        left, right, replacement = edit
        pair[1] = pair[1][:left] + replacement + pair[1][len(pair[1])-right:]
    # Keep source discrepancies visible in both languages without changing
    # the spoken transcript, its block numbers or existing bookmarks.
    if 'context' in changes:
        assert len(changes['context']) == len(page['details']) == 2
        page['details'] = [date + '\n\n' + note for date, note in zip(page['details'], changes['context'])]
    for key, label in changes.get('speakerBefore', {}).items():
        parts = page['blocks'][int(key)]['parts']
        assert 'cue' in parts[0] and len(label) == 2 and all(x.endswith(':') for x in label)
        parts.insert(0, {'copy': label})
    # Reconsider silent sentences from earlier editions. Speaker labels
    # have neither a cue nor an unspoken flag and stay outside the timeline.
    for block in page['blocks']:
        for part in block.get('parts', []):
            if part.pop('unspoken', False):
                part['cue'] = len(page['cues'])
                page['cues'].append([-1, -1, -1])
    for key, value in changes.get('noteText', {}).items():
        page['blocks'][int(key)]['note'][0] = value
    for key, value in changes.get("captionText", {}).items():
        page["blocks"][int(key)]["caption"][0] = value
    lines = [p for b in page['blocks'] for p in b.get('parts', []) if 'cue' in p]
    for key, en in changes.get('english', {}).items():
        lines[int(key)]['copy'][0] = en
    # Broadcast-only remarks inside an existing paragraph. Indices refer
    # to the original spoken text, excluding printed speaker labels.
    for key, pairs in changes.get('after', {}).items():
        target = lines[int(key)]
        paragraph = next(b['parts'] for b in page['blocks'] if any(
            part is target for part in b.get('parts', [])))
        pos = next(i for i, part in enumerate(paragraph) if part is target) + 1
        for pair in pairs:
            if all(s.endswith(':') for s in pair):
                paragraph.insert(pos, {'copy': pair})
                pos += 1
                continue
            paragraph.insert(pos, {'copy': pair, 'cue': len(page['cues'])})
            page['cues'].append([-1, -1, -1])
            pos += 1
    for key, label in changes.get('speakers', {}).items():
        target = lines[int(key)]
        paragraph = next(b['parts'] for b in page['blocks'] if any(
            part is target for part in b.get('parts', [])))
        pos = next(i for i, part in enumerate(paragraph) if part is target)
        assert target['copy'][0].startswith(label[0])
        target['copy'][0] = target['copy'][0][len(label[0]):].lstrip()
        paragraph.insert(pos, {'copy': label})
    # Parallel sentence cuts are character offsets into the edited bilingual
    # pair. Preserve punctuation and the first cue for before/after comparison.
    for key, cuts in changes.get('split', {}).items():
        target = lines[int(key)]
        paragraph = next(b['parts'] for b in page['blocks'] if any(
            part is target for part in b.get('parts', [])))
        pos = next(i for i, part in enumerate(paragraph) if part is target)
        en, ru = target['copy']
        fragments = []
        a = b = 0
        for x, y in [*cuts, (len(en), len(ru))]:
            assert a < x <= len(en) and b < y <= len(ru)
            pair = [en[a:x].strip(), ru[b:y].strip()]
            assert all(pair)
            cue = target['cue']
            if fragments:
                cue = len(page['cues'])
                page['cues'].append([-1, -1, -1])
            fragments.append({'copy': pair, 'cue': cue})
            a, b = x, y
        assert [' '.join(p['copy'][i] for p in fragments) for i in (0, 1)] == [en, ru]
        paragraph[pos:pos+1] = fragments
    if 'order' in changes:
        # Keep each English/Russian pair intact when the broadcast and
        # print editions put paragraphs in a different order.
        order = changes['order']
        old = [p for key in order for p in page['blocks'][int(key)]['parts']]
        lookup = {p['cue']: p for p in old}
        assert sorted(lookup) == sorted(i for group in order.values() for i in group)
        for key, group in order.items():
            page['blocks'][int(key)]['parts'] = [lookup[i] for i in group]
    # A note may actually be spoken, for example a question for listeners.
    # Preserve both languages and the original block order in that case.
    for index in changes.get('spokenNotes', []):
        block = page['blocks'][index]
        assert set(block) == {'note'}
        page['blocks'][index] = {'parts': [{'copy': block['note'], 'cue': len(page['cues'])}]}
        page['cues'].append([-1, -1, -1])
    for source, start, target in changes.get('moveParts', []):
        # A closing announcement or a riddle may precede the answer in print
        # and occur elsewhere on the recording. Keep the bilingual pair together.
        block = page['blocks'][source]
        destination = page['blocks'][target]
        assert source != target and 0 <= start < len(block['parts'])
        destination['parts'].extend(block['parts'][start:])
        del block['parts'][start:]
    for key, pairs in changes.get('insert', {}).items():
        restored = []
        for pair in pairs:
            restored.append({'copy': pair, 'cue': len(page['cues'])})
            page['cues'].append([-1, -1, -1])
        page['blocks'].insert(int(key), {'parts': restored})
    # A printed paragraph break can interrupt a spoken sentence. Keep
    # both cue IDs and the following paragraph's remaining sentences.
    for index in changes.get('continueParagraph', []):
        assert 0 < index < len(page['blocks'])
        previous, current = page['blocks'][index-1:index+1]
        assert previous['parts'] and len(current['parts']) > 1
        previous['parts'].append(current['parts'].pop(0))
    # Reposition a music marker while preserving the order of spoken parts.
    for source, target in changes.get('moveMusic', []):
        blocks = page['blocks']
        assert 0 <= source < len(blocks) and 0 <= target < len(blocks) and source != target
        assert blocks[source].get('note', [None])[0] == '(MUSIC)'
        blocks.insert(target, blocks.pop(source))
    blocks = []
    for block in page['blocks']:
        if 'Automatic translation and approximate timing' in block.get('note', [''])[0]:
            continue
        if 'parts' in block:
            keep = []
            for part in block['parts']:
                en = part['copy'][0]
                if not any(c.isascii() and c.isalnum() for c in en):
                    continue
                if keep and (keep[-1]['copy'][0].endswith('Wrangell-St.') or
                             (en == 'EDT.' and keep[-1]['copy'][0].endswith('3 a.m.'))):
                    keep[-1]['copy'][0] += ' ' + en
                else:
                    keep.append(part)
            if not keep:
                continue
            block['parts'] = keep
        blocks.append(block)
    page['blocks'] = blocks
    if changes.get('textOnly'):
        page['textOnly'] = True
        page['details'] = [s.rsplit(' · ', 1)[0] for s in page['details']]
        page['blocks'] = [b for b in blocks if 'download' not in b]
        page['blocks'].insert(0, {'note': [
            'The original recording contains no audible speech. This episode is available for reading only.',
            'В исходной записи нет слышимой речи. Выпуск доступен только для чтения.']})
    return page


def apply(doc, times):
    doc['cues'] = []
    slots = iter(times)
    end = 0
    for block_id, block in enumerate(doc['blocks']):
        for part in block.get('parts', []):
            assert all(part['copy'])
            if 'cue' not in part:
                assert part['copy'][0].endswith(':')
                continue
            delta = next(slots)
            if delta is None:
                del part['cue']
                part['unspoken'] = True
                continue
            gap, duration = delta
            assert gap >= 0 and duration > 0
            start = end + gap
            end = start + duration
            part['cue'] = len(doc['cues'])
            doc['cues'].append([start, end, block_id])
    assert not list(slots) and bool(doc['cues']) != bool(doc.get('textOnly'))
    return json.dumps(doc, ensure_ascii=False).encode()


def rebuild(series):
    pin = json.loads(Path(__file__).with_name('pins.json').read_text())[series]
    original, edits = Path('original.zip'), Path(series+'.patch.xz')
    assert digest(original) == pin['original']
    assert digest(edits) == pin['patch']
    entries = json.loads(lzma.decompress(edits.read_bytes()))
    assert len(entries) == pin['count']
    h = hashlib.sha256()
    with ZipFile(original) as src, ZipFile('texts.zip','w') as dst:
        for i,(changes,times,overrides) in enumerate(entries,1):
            name = f'{i}.json'
            doc = prepare(json.loads(src.read(name)), changes)
            assert doc['episode'] == i
            raw = apply(doc,times)
            h.update(raw)
            dst.writestr(ZipInfo(name), raw, ZIP_DEFLATED)
    assert h.hexdigest() == pin['pages']
    print(series, len(entries), digest(Path('texts.zip')))


if __name__ == '__main__':
    rebuild(sys.argv[1])
