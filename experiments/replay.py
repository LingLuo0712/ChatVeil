"""Measure coverage and conflicts on frozen Privacy Filter Q4 predictions."""
import ast
from collections import Counter
import json

from chatveil.spans import ReviewRequired, Span, rule_spans, validate_spans
from experiments.compare import DATA, fixture, score

# A suffix is covered, but not necessarily a telephone number.
TYPES = {"电话": "电", "身份证": "证", "自定义": "词", "尾号": "尾"}


def replay(name):
    lines = (DATA / (name+".log")).read_text().split("bias 5\n")[1].split("hybrid False")[0]
    records = [s for s in lines.splitlines() if s[:1].isdigit()]
    samples = (DATA / (name+".txt")).read_text().splitlines()
    totals = Counter()
    for number, (record, sample) in enumerate(zip(records, samples, strict=True), 1):
        text, gold = fixture(sample)
        idx, values = record.split(" ", 1)
        expected, prediction = values.split("] [")
        if int(idx) != number or set(ast.literal_eval(expected+"]")) != gold:
            raise ValueError("fixture and log mismatch")
        original = set(ast.literal_eval("["+prediction))
        extra = {(s.start, s.end, TYPES[s.kind]) for s in rule_spans(text, ["雾蓝风筝"])}
        candidates = original | extra
        totals.update(score(gold, candidates))
        try:
            validate_spans(text, [Span(*item) for item in candidates])
        except ReviewRequired:
            totals["conflicting_messages"] += 1
    return totals


if __name__ == "__main__":
    for name in ("samples", "holdout"):
        print(name, json.dumps(replay(name)))
