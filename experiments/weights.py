"""One-time download step, separate from the offline worker."""

import argparse
import hashlib
from pathlib import Path
import shutil
import tempfile
from urllib.request import urlopen

from chatveil.worker import FILES

BASE = (
    "https://huggingface.co/openai/privacy-filter/resolve/7ffa9a043d54d1be65afb281eddf0ffbe629385b/"
)


def verify(path, expected):
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise SystemExit("Model digest mismatch. Use a clean directory.")


def prepare(root):
    for name, digest in FILES.items():
        dest = root / name
        dest.parent.mkdir(exist_ok=True, parents=True)
        if not dest.exists():
            with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
                path = Path(tmp) / "download"
                with urlopen(BASE + name, timeout=180) as stream, path.open("wb") as output:
                    shutil.copyfileobj(stream, output)
                verify(path, digest)
                path.rename(dest)
        verify(dest, digest)
        print("Verified", name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    prepare(parser.parse_args().directory)
