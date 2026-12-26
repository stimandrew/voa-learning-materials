"""Recover pinned FastConformer measurements when the batch artifact has expired."""
import base64
import hashlib
import io
from pathlib import Path
import re
import subprocess
import tarfile

JOBS = {
    156520748536: "f15eff20f506d20d5d697d715a33de8db7101cd75352d140fb16e6e1cbbe1183",
    156520748745: "37c73c96ff5f77b7e87b921988c01502ae7104164ec0fbc2202ef378a684e86a",
    156520748863: "1fd0a530ef7c664eea62178234e765455735401cfa1f95dea77b0448a199fbcd",
    156520748868: "e5f85bb9c83825d6faa9c8b0499deeff84fa8939f2342c8614b18d8c424fafb5",
    156520748949: "626745c5d1ba9a39845d16747b137c7dc91ffe7055ca0e036b7c3e55a920d405",
}


def recover(folder):
    folder.mkdir(parents=True, exist_ok=True)
    expected = {f"history/{n}.{ext}" for n in range(1, 241) for ext in ("bin", "json")}
    for job, digest in JOBS.items():
        url = f"repos/stimandrew/voa-learning-materials/actions/jobs/{job}/logs"
        logs = subprocess.check_output(["gh", "api", "--allow-escape-sequences", url])
        raw = base64.b64decode(b"".join(re.findall(rb"Z TIMINGS ([A-Za-z0-9+/=]+)", logs)), validate=True)
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError(f"Unexpected measurements from job {job}")
        with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
            for member in archive:
                if member.isfile() and member.name in expected:
                    (folder / Path(member.name).name).write_bytes(archive.extractfile(member).read())
                    expected.remove(member.name)
    if expected:
        raise ValueError(f"Missing {len(expected)} measurements")


if __name__ == "__main__":
    recover(Path("measurements/history"))
