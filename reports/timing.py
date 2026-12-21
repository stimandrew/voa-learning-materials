"""Recompute sentence intervals from original English speech, keeping silent text readable."""
from pathlib import Path
import re
import sys
import numpy as np
from rapidfuzz.distance import Levenshtein

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'stories'))
from align import adjust_start, recognize, words


def tokens(text):
    text = re.sub(r'\b([A-Za-z])\.([A-Za-z])\.', r'\1\2', text)
    return words(text.replace('–', ' ').replace('%', ' percent '))


def timing(doc, speech, levels, overrides=None):
    """Match transcript monotonically. Require evidence before highlighting a heading or credit."""
    overrides = overrides or {}
    duration = speech['duration']
    assert abs(len(levels)*20 - duration) <= 20
    hyp = recognize(speech['tokens'])
    # Treat a spoken “I am” and a written “I’m” as the same introduction.
    for i in range(len(hyp)-2, -1, -1):
        if hyp[i][0] == 'i' and hyp[i+1][0] == 'am':
            hyp[i:i+2] = [('im',hyp[i][1],hyp[i+1][2])]
    ref, rows = [], []
    for bi, block in enumerate(doc['blocks']):
        for p in block.get('parts', []):
            if 'cue' not in p:
                assert p['copy'][0].endswith(':')
                continue
            i = len(ref)
            ref.extend(tokens(p['copy'][0]))
            rows.append((i, len(ref), bi, p))
    # A subtitle often repeats the start of the next sentence verbatim.
    # Exclude it before alignment when only one copy can be heard.
    omitted = {i for i,value in overrides.items() if value is None}
    def anchors_for(skip):
        ids = [k for i,(a,b,_,_) in enumerate(rows) if i not in skip for k in range(a,b)]
        exact, near = {}, {}
        for op,a,b,c,d in Levenshtein.opcodes([ref[i] for i in ids], [h[0] for h in hyp]):
            if op == 'equal':
                exact.update(zip(ids[a:b],range(c,d)))
            if op in ('replace','equal'):
                near.update(zip(ids[a:b],range(c,d)))

        return exact, near

    exact, near = anchors_for(omitted)
    for i,(a,b,_,p) in enumerate(rows):
        if i in overrides or b==a or b-a>12 or re.search(r'[.!?…”":]$',p['copy'][0]):
            continue
        hits = [k for k in range(a,b) if k in exact]
        if not hits:
            continue
        shared = 0
        for other in (i-1,i+1):
            if 0 <= other < len(rows):
                x,y = rows[other][:2]
                shared += sum(ref[k] in (ref[u] for u in range(x,y) if u not in exact) for k in hits)
        if shared >= len(hits):
            omitted.add(i)
    if omitted:
        exact, near = anchors_for(omitted)

    evidence = []
    for a,b,_,p in rows:
        hits = [k for k in range(a,b) if k in exact]
        found = [k for k in range(a,b) if k in near]
        strong = bool(hits) and (len(hits) >= 3 or len(hits)*2 >= b-a)
        evidence.append((strong, hits, found))
    anchors = [i for i,(ok,_,_) in enumerate(evidence) if ok]
    first = anchors[0] if anchors else len(rows)
    last = anchors[-1] if anchors else -1
    spoken_rows = set()
    for j,(a,b,bi,p) in enumerate(rows):
        strong, hits, found = evidence[j]
        en = p['copy'][0]
        spoken = strong or (first < j < last and (len(hits) >= 2 or
            (found and len(found)*2 >= b-a and (hits or b-a <= 4))))
        if not hits and not re.search(r'[.?!…”"]$', en) and not re.search(r'\d',en):
            spoken = False
        if j in overrides:
            spoken = overrides[j] is not None
        if spoken:
            spoken_rows.add(j)

    # Realign after removing silent passages. Otherwise, a word in a credit
    # can steal the opening word of the next spoken sentence.
    exact, near = anchors_for(set(range(len(rows))) - spoken_rows)
    cues, report = [], []
    for j,(a,b,bi,p) in enumerate(rows):
        en = p['copy'][0]
        hits = [k for k in range(a,b) if k in exact]
        found = [k for k in range(a,b) if k in near]
        spoken = j in spoken_rows and (found or j in overrides)
        old = doc['cues'][p.pop('cue')][0]
        report.append([j, b-a, len(hits), old, None, None, None, en])
        if not spoken:
            p['unspoken'] = True
            continue
        if j in overrides:
            start,end = overrides[j]
        else:
            left, right = found[0], found[-1]
            # Do not let an isolated substitution across a long music break
            # drag the sentence into the credits or the preceding interview.
            if hits:
                while left < hits[0] and hyp[near[hits[0]]][1]-hyp[near[left]][1] > 1700*(hits[0]-left)+900:
                    left += 1
                    while left not in near:
                        left += 1
                while right > hits[-1] and hyp[near[right]][1]-hyp[near[hits[-1]]][1] > 1700*(right-hits[-1])+900:
                    right -= 1
                    while right not in near:
                        right -= 1
            u,v = near[left],near[right]
            start = hyp[u][1]
            prev = hyp[u-1][2]+160 if u else 0
            start -= min(360*(left-a), max(0,start-prev))
            start = adjust_start(start,levels)
            end = hyp[v][2]+380+min(1300,290*(b-1-right))
        if a in exact:
            report[-1][6] = hyp[exact[a]][1]
        if cues:
            start = max(start,cues[-1][0]+140)
            if start-cues[-1][1] <= 750:
                cues[-1][1] = start
        p['cue'] = len(cues)
        cues.append([start,min(duration,max(end,start+140)),bi])
    assert all(0<=a<b<=duration for a,b,_ in cues), doc['episode']
    for row,(_,_,_,p) in zip(report,rows):
        if 'cue' in p:
            row[4:6] = cues[p['cue']][:2]
    doc['cues'] = cues
    return report, len(hyp)
