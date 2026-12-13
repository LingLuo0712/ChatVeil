"""One batch per process, no model downloads. stdin/stdout are private pipes."""

import hashlib
import json
import os
import sys
from pathlib import Path

from .sandbox import restrict

FILES = {
    "tokenizer.json": "0614fe83cadab421296e664e1f48f4261fa8fef6e03e63bb75c20f38e37d07d3",
    "onnx/model_q4.onnx": "8f7dee8b46d096f052b359375dfba5d983cc4d18c44a783bf548615c472f8dea",
    "onnx/model_q4.onnx_data": "f30998e28c71c5374cc7e8b7de8f0f83e981592c0c2d652d2ad4928454dbb496",
}
TYPES = ("账号", "地址", "日期", "邮箱", "姓名", "电话", "链接", "秘密")


def load(root):
    for name, digest in FILES.items():
        with (root / name).open("rb") as src:
            if hashlib.file_digest(src, "sha256").hexdigest() != digest:
                raise ValueError("wrong weights")
    import numpy as np
    import onnxruntime as ort
    from tokenizers import Tokenizer

    tok = Tokenizer.from_file(str(root / "tokenizer.json"))
    cfg = ort.SessionOptions()
    cfg.intra_op_num_threads = 2
    cfg.inter_op_num_threads = 1
    cfg.log_severity_level = 4
    model = ort.InferenceSession(
        str(root / "onnx/model_q4.onnx"), cfg, providers=["CPUExecutionProvider"]
    )
    edges = np.full((33, 33), -np.inf)
    ready = [0] + [i for i in range(1, 33) if i % 4 in (3, 0)]
    begin = [0] + [i for i in range(1, 33) if i % 4 in (1, 0)]
    edges[np.ix_(ready, begin)] = 0
    for b in range(1, 33, 4):
        edges[b : b + 2, b + 1 : b + 3] = 0

    def predict(text):
        enc = tok.encode(text)
        ids, offsets = enc.ids, enc.offsets
        if not ids and text:
            raise ValueError("missing tokens")
        result = []
        for start in range(0, len(ids), 384):
            a = np.asarray([ids[start : start + 512]], dtype=np.int64)
            logits = model.run(None, {"input_ids": a, "attention_mask": np.ones_like(a)})[0][0]
            if logits.shape != (a.size, 33) or not np.isfinite(logits).all():
                raise ValueError("invalid logits")
            logits[:, 0] -= 5
            score = edges[0] + logits[0]
            back = []
            for row in logits[1:]:
                paths = score[:, None] + edges
                back.append(paths.argmax(0))
                score = paths.max(0) + row
            path = [(score + edges[:, 0]).argmax()]
            for choices in reversed(back):
                path.append(choices[path[-1]])
            for i, k in enumerate(reversed(path), start):
                if not k:
                    continue
                left, right = offsets[i]
                if k % 4 in (2, 3):
                    left = result.pop()[0]
                result.append((left, right, TYPES[(k - 1) // 4]))
            if start + 512 >= len(ids):
                break
        return result

    return predict


def main():
    os.environ.update(TOKENIZERS_PARALLELISM="false", OPENBLAS_NUM_THREADS="1")
    if os.name == "nt":
        # Windows adapter has no general plaintext ingress. No seccomp emulation.
        from .win_fixture import TEXTS

        if sys.stdin.buffer.read(1):
            raise ValueError("fixture input only")
        predict = load(Path(sys.argv[1]))
        json.dump([predict(t) for t in TEXTS], sys.stdout)
        return
    restrict()
    predict = load(Path(sys.argv[1]))
    predict("测试")
    restrict(files=True)
    data = json.load(sys.stdin.buffer)
    json.dump([predict(text) for text in data], sys.stdout)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.exit(1)
