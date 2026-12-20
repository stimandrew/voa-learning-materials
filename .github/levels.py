"""Collect 20 ms RMS levels for checking speech boundaries independently of CTC."""
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

import imageio_ffmpeg
import numpy as np

base = 'https://github.com/stimandrew/voa-learning-materials/releases/download/stories-v1/'
def fetch(name):
    return subprocess.check_output(['curl', '--retry', '5', '--retry-all-errors', '-fsSL', base+name])

catalog = fetch('catalog.zip')
assert hashlib.sha256(catalog).hexdigest() == '066796f658faaaea5116a0c558737c51c9b1c4cd30ff3b19318bff3dc4594457'
files = json.loads(ZipFile(io.BytesIO(catalog)).read('stories-files.json'))
Path('levels').mkdir(exist_ok=True)
with ZipFile(io.BytesIO(fetch(files[int(sys.argv[1])]['file']))) as batch:
    for name in batch.namelist():
        n = int(Path(name).stem)
        body = batch.read(name)
        assert hashlib.sha256(body).hexdigest() == files[n]['sha']
        audio = ZipFile(io.BytesIO(body)).read(f'audio/{n}.mp3')
        raw = subprocess.check_output([imageio_ffmpeg.get_ffmpeg_exe(), '-v', 'error', '-i', 'pipe:0',
                                       '-ac', '1', '-ar', '16000', '-f', 'f32le', 'pipe:1'], input=audio)
        x = np.frombuffer(raw, np.float32)
        energy = np.mean(np.square(x[:len(x)//320*320].reshape(-1,320)), axis=1)
        (-10*np.log10(1e-10+energy)).clip(0,100).round().astype('u1').tofile(f'levels/{n}.bin')
