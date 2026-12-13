"""Repeatable evaluation on synthetic fixtures only."""

import sys
from collections import Counter
from pathlib import Path

from chatveil.detection import detect
from chatveil.recognition import model_batch
from experiments.compare import DATA, fixture, score

TYPES = dict(
    zip(
        [
            "姓名",
            "电话",
            "身份证",
            "邮箱",
            "地址",
            "日期",
            "秘密",
            "账号",
            "链接",
            "自定义",
            "敏感",
            "财务",
            "健康",
            "身份",
            "位置",
            "商业秘密",
        ],
        "人电证邮址日密账链词混财健身位商",
        strict=True,
    )
)
KEYS = ("雾蓝风筝", "紫色海豚")
if __name__ == "__main__":
    datasets = [
        DATA / "samples.txt",
        DATA / "holdout.txt",
        Path("tests/synthetic.txt"),
        Path("tests/challenge.txt"),
        Path("tests/final_check.txt"),
        Path("tests/unseen.txt"),
    ]
    cases = [list(map(fixture, src.read_text().splitlines())) for src in datasets]
    for src, rows in zip(datasets, cases):
        it = iter(model_batch([text for text, _ in rows], sys.argv[1]))
        total = Counter()
        for i, (text, gold) in enumerate(rows, 1):
            spans = detect(text, next(it), KEYS)
            pred = {(s.start, s.end, TYPES[s.kind]) for s in spans}
            stats = score(gold, pred)
            if stats["covered"] < len(gold):
                print("miss", i)
            total.update(stats)
            total["mixed"] += sum(s.kind == "敏感" for s in spans)
        print(src.name, dict(total))
