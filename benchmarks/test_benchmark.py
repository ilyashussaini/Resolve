from unittest import TestCase

from corpus import STORIES, generate
from run import metrics, score


class BenchmarkTests(TestCase):
    def test_corpus_is_seeded_balanced_and_prefix_stable(self):
        rows = list(generate(40, 482))
        self.assertEqual(rows[:13], list(generate(13, 482)))
        self.assertEqual(set(STORIES), {story for story, _, _ in rows[:20]})
        self.assertNotEqual(rows, list(generate(40, 483)))
        self.assertEqual(len({r["orders"][0]["order_id"] for _, r, _ in rows}), 40)

    def test_wrong_target_currency_or_amount_counts_as_incorrect(self):
        corpus = [row for row in generate(20, 482) if row[0] == "double_capture"]
        _, _, (target, cents, currency) = corpus[0]
        for proposal in [(target+"x", cents, currency), (target, cents+1, currency), (target, cents, "GBP")]:
            self.assertEqual(score(corpus, lambda _: ({"duplicate_charge"}, proposal))["incorrect_refunds"], 1)
        self.assertEqual(metrics(0, 0, 1)["precision"], None)
