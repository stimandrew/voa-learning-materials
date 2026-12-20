"""Align a reviewed English transcript to CTC tokens. All times are MP3 milliseconds."""
import json
import re
from pathlib import Path
from statistics import median

import numpy as np
from rapidfuzz.distance import Levenshtein


def words(text):
    text = re.sub(r"^[A-Z ’'.-]{2,}:\s*", "", text)
    return re.findall('[a-z0-9]+', text.lower().replace("’", "").replace("'", ""))


def recognize(tokens):
    # The model emits word pieces. Preserve both edges of each lexical word,
    # ignoring punctuation that can be emitted during the closing music.
    spans = []
    for ms, piece in tokens:
        if piece.startswith(' ') or not spans:
            spans.append([ms, ms, ''])
        if re.search('[a-zA-Z0-9]', piece):
            if not spans[-1][2]:
                spans[-1][0] = ms
            spans[-1][1] = ms
            spans[-1][2] += piece
    return [(word, a, b) for a,b,piece in spans for word in words(piece)]


def match(page, tokens):
    hyp = recognize(tokens)
    ref, ranges = [], []
    for block in page['blocks']:
        for part in block.get('parts', []):
            if 'cue' in part:
                start = len(ref)
                ref.extend(words(part['copy'][0]))
                ranges.append((start, len(ref), part))
    exact, near = {}, {}
    for op,a,b,c,d in Levenshtein.opcodes(ref, [h[0] for h in hyp]):
        if op == 'equal':
            exact.update(zip(range(a,b),range(c,d)))
        if op in ('replace','equal'):
            near.update(zip(range(a,b),range(c,d)))
    return hyp, ref, ranges, exact, near


def adjust_start(t, levels):
    # Locate a quiet to voiced transition close to the first English token.
    # Use token onset alone over music or continuous speech.
    frame = round(t / 20)
    seg = levels[max(0,frame-16):frame+17]
    if len(seg) < 20:
        return max(0,t-60)
    gate = min(54, max(34, np.percentile(seg, 20)+12))
    for dist in range(12):
        for i in (frame-dist, frame+dist):
            if i >= 6 and i+4<len(levels) and min(levels[i-5:i]) >= gate and levels[i] < gate and (levels[i:i+4]<gate).sum() >= 3:
                return max(0,i*20-80)
    return max(0,t-40)


# Manually checked boundaries for overlapping dialogue, merged tokens,
# abbreviated titles and closing music. Keyed by episode and source cue.
edges = {
    (20,11):(17640,18500), (20,12):(18540,None), (20,180):(None,823300),
    (25,5):(38200,None), (73,0):(1360,3000), (73,2):(7760,None),
    (89,0):(5200,7000), (89,2):(11600,None), (95,129):(None,814800),
    (97,132):(None,892300), (100,126):(None,884900), (108,125):(None,884900),
    (121,0):(None,6400), (121,1):(29400,None), (125,126):(None,852100),
    (135,0):(480,5000), (135,132):(None,892400), (136,149):(None,851000),
    (153,126):(None,884800), (169,65):(255100,256400), (169,69):(267500,268800),
    (170,0):(240,4800), (170,219):(None,892000),
}

def align(page, speech, levels, debug):
    hyp, ref, rows, exact, near = match(page, speech['tokens'])
    duration = speech['duration']
    assert abs(len(levels)*20-duration) <= 20
    starts, ends = [], []
    for a,b,p in rows:
        found = [k for k in range(a,b) if k in near]
        hits = [k for k in found if k in exact]
        start = end = None
        if found:
            first, last = near[found[0]], near[found[-1]]
            start = hyp[first][1]
            end = hyp[last][2]+360
            if found[0] > a:
                prev = hyp[first-1][2]+200 if first else 0
                start -= min(360*(found[0]-a), max(0,start-prev))
            if b-found[-1]>1:
                end += 290*(b-1-found[-1])
        left, right = edges.get((page['episode'],p['old']), (None,None))
        start, end = left if left is not None else start, right or end
        starts.append(start)
        ends.append(end)
        debug.append([p['old'],len(hits),b-a, start, end, ' '.join(ref[a:b])])
    for j,t in enumerate(starts):
        if t is None:
            right = next((k for k in range(j+1,len(rows)) if starts[k] is not None),len(rows))
            stop = starts[right] if right<len(rows) else duration
            prev = ends[j-1] if j else 0
            start = min(prev+200,stop-400*(right-j))
            starts[j] = max(start,starts[j-1]+150 if j else 0)
            ends[j] = starts[j] + min(1200,(stop-start)//(right-j))
    cues = []
    blocks = {id(p):bi for bi,b in enumerate(page['blocks']) for p in b.get('parts',[])}
    for j,(a,b,p) in enumerate(rows):
        t = adjust_start(starts[j],levels)
        if cues:
            t = max(t,cues[-1][0]+140)
            cues[-1][1] = min(t, cues[-1][1]) if t-cues[-1][1]>700 else t
        p['cue'] = j
        cues.append([t, min(duration,max(t+140,ends[j])), blocks[id(p)]])
    assert all(0<=a<b<=duration for a,b,_ in cues), page['episode']
    page['cues']=cues
    return len(exact),len(ref)
