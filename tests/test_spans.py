import unittest

from chatveil.spans import ReviewRequired, Span, rule_spans, validate_spans


class SpanTests(unittest.TestCase):
    def test_offsets_keep_original_bytes(self):
        for value in ("１３８００００００００", "一三九零零零零零零零零",
                      "+86 138-0000-0000", "132.0000.0000", "幺三八〇〇〇〇〇〇〇〇"):
            with self.subTest(value=value):
                text = "🌙电话：" + value + "，好。"
                hit, = rule_spans(text)
                self.assertEqual(hit.kind, "电话")
                self.assertEqual(text[hit.start:hit.end], value)

    def test_separate_ids_and_suffixes(self):
        text = "证件99000020001340002Ｘ 尾号是０９３１"
        self.assertEqual([(s.kind, text[s.start:s.end]) for s in rule_spans(text)],
                         [("身份证", "99000020001340002Ｘ"), ("尾号", "０９３１")])

    def test_literal_keywords_and_placeholder(self):
        text = "「姓名01」a+b和a+b"
        self.assertEqual(rule_spans(text, ["a+b", "a+b"]),
                         [Span(6, 9, "自定义"), Span(10, 13, "自定义")])
        for bad in ("abc", [""], ["  "]):
            with self.assertRaises((ValueError, TypeError)):
                rule_spans(text, bad)

    def test_conflicts_must_stop(self):
        for spans in ([Span(-1, 2, "人")], [Span(0, 4, "人")],
                      [Span(1, 1, "人")], [Span(True, 2, "人")],
                      [Span(0, 2, "人"), Span(0, 2, "地址")],
                      rule_spans("哈哈哈", ["哈哈"])):
            with self.assertRaises(ReviewRequired):
                validate_spans("哈哈哈", spans)

    def test_adjacent_and_duplicates(self):
        a, b = Span(0, 1, "人"), Span(1, 2, "人")
        self.assertEqual(validate_spans("甲乙", [b, a, b]), (a, b))

    def test_no_substring_of_long_number(self):
        self.assertFalse(rule_spans("3138000000004"))
