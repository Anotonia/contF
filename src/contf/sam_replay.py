import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory

from .sam_library import build


def replay(input_dir, expected_dir):
    digests = {}
    with TemporaryDirectory() as scratch:
        out = Path(scratch)
        build(input_dir, out)
        for name in ("baselines.json", "patterns.json"):
            generated = (out / name).read_bytes()
            if generated != (expected_dir / name).read_bytes():
                raise ValueError(f"Replay mismatch: {name}")
            digests[name] = hashlib.sha256(generated).hexdigest()
    return digests
