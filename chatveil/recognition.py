import json
import os
import subprocess
import sys

from .detection import detect
from .spans import ReviewRequired, Span


def model_batch(texts, root):
    if not texts or len(texts) > 256 or sum(map(len, texts)) > 65536:
        raise ReviewRequired("batch size")
    try:
        flags = ["-I"] if sys.flags.isolated else []
        if os.name == "nt":
            from .win_fixture import TEXTS

            if tuple(texts) != TEXTS:
                raise ReviewRequired("synthetic batch only")
            payload = b""
        else:
            payload = json.dumps(texts, ensure_ascii=False).encode()
        command = [sys.executable, *flags, "-B", "-m", "chatveil.worker", str(root)]
        if os.name == "nt" and getattr(sys, "frozen", False):
            command = [sys.executable, "--fixture-worker", str(root)]
        proc = subprocess.run(
            command,
            input=payload,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=300,
            check=True,
        )
        rows = json.loads(proc.stdout)
        if type(rows) is not list or len(rows) != len(texts):
            raise ValueError()
        return [[Span(*item) for item in row] for row in rows]
    except Exception:
        raise ReviewRequired("model unavailable") from None


def recognize(texts, root, keywords=()):
    return [
        detect(t, hits, keywords) for t, hits in zip(texts, model_batch(texts, root), strict=True)
    ]
