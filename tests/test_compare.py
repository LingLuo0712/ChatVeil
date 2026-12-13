import unittest

from experiments.compare import align, fixture, score
from experiments.replay import replay


class CompareTests(unittest.TestCase):
    def test_hallucinated_values_and_wrong_rows(self):
        spans, rejected = align(["小林", "明天见"], "1|人|老林\n2|人|小林\n0|人|小林\n1|人|小林")
        self.assertEqual(rejected, 3)
        self.assertEqual(spans, [{(0, 2, "人")}, set()])

    def test_multiple_occurrences(self):
        text, gold = fixture("🌙[人|小林]和[人|小林]")
        spans, rejected = align([text], "1|人|小林")
        self.assertEqual(rejected, 0)
        self.assertEqual(score(gold, spans[0])["exact"], 2)

    def test_partial_is_not_coverage(self):
        gold = {(0, 3, "人")}
        self.assertEqual(score(gold, {(0, 2, "人")})["covered"], 0)
        result = score(gold, {(0, 3, "电")})
        self.assertEqual((result["covered"], result["exact"]), (1, 0))

    def test_frozen_data(self):
        self.assertEqual(replay("samples")["gold"], 31)
        self.assertEqual(replay("holdout")["gold"], 32)
