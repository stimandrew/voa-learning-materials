"""Measure English CTC emissions in overlapping windows of verified public MP3s."""
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import zipfile

import imageio_ffmpeg
import numpy as np
import sherpa_onnx

BASE = 'https://github.com/stimandrew/voa-learning-materials/releases/download/stories-v1/'
model = Path('sherpa-onnx-nemo-fast-conformer-ctc-en-24500-int8')
recognizer = sherpa_onnx.OfflineRecognizer.from_nemo_ctc(
    model=str(model/'model.int8.onnx'), tokens=str(model/'tokens.txt'), num_threads=2)


def fetch(name, sha, *args):
    data = subprocess.check_output(['curl', '--retry', '5', '--retry-all-errors', '-fsSL', *args, BASE+name])
    if hashlib.sha256(data).hexdigest() != sha:
        raise ValueError(name)
    return zipfile.ZipFile(io.BytesIO(data))


def measure(mp3, levels=None, *, short_windows=False):
    pcm = subprocess.check_output([imageio_ffmpeg.get_ffmpeg_exe(), '-v', 'error', '-i', 'pipe:0',
                                   '-ac', '1', '-ar', '16000', '-f', 'f32le', 'pipe:1'], input=mp3)
    audio = np.frombuffer(pcm, np.float32)
    if levels is not None:
        energy = np.mean(np.square(audio[:len(audio)//320*320].reshape(-1,320)), axis=1)
        (-10*np.log10(1e-10+energy)).clip(0,100).round().astype('u1').tofile(levels)
    tokens = []
    step = 18 if short_windows else 36
    for start in range(0, len(audio), 16000*step):
        base = max(0, start - 16000*3)
        stream = recognizer.create_stream()
        window = audio[base:start+16000*(step+3)]
        if short_windows:
            # Only normalize the recognizer input. Keep the original gain for RMS.
            window = window * min(12., .9 / max(.001, float(np.max(np.abs(window)))))
        stream.accept_waveform(16000, window)
        recognizer.decode_stream(stream)
        for token, stamp in zip(stream.result.tokens, stream.result.timestamps, strict=True):
            ms = round(base/16 + stamp*1000)
            if start//16 <= ms < start//16 + step*1000:
                tokens.append([ms, token])
    if levels is None and len(tokens) < 50:
        raise ValueError('No English speech detected')
    return dict(duration=len(audio)//16, tokens=tokens)


if __name__ == '__main__':
    with fetch('catalog.zip', '066796f658faaaea5116a0c558737c51c9b1c4cd30ff3b19318bff3dc4594457') as archive:
        files = json.loads(archive.read('stories-files.json'))
    Path('output').mkdir(exist_ok=True)
    first = int(sys.argv[1])
    for n in range(first, 182 if first == 172 else first + 9):
        row = files[n]
        start = row['offset']
        with fetch(row['file'], row['sha'], '--range', f"{start}-{start+row['size']-1}") as archive:
            data = measure(archive.read(f'audio/{n}.mp3'))
        print(n, data['duration'], len(data['tokens']), flush=True)
        Path(f'output/{n}.json').write_text(json.dumps(dict(sha=row['sha'], **data), ensure_ascii=False))
