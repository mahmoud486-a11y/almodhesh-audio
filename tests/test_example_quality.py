"""جودة جمل الأمثلة: قواعد موحّدة في التوليد والمراجعة والتعبئة، وتطبيق إعادة الصياغة بشرط الصلاحية، ودرس اليوم."""
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import news_daily as nd  # noqa: E402
import word_examples as we  # noqa: E402

DATA = {"stories": [{"news_ids": [1], "headline": "h", "summary": "s", "headline_ar": "ع", "summary_ar": "م"}],
        "words": [{"en": "deadlock", "ar": "جمود", "example_en": "The dog did not attack the deadlock.", "example_ar": "ترجمة قديمة"}]}


class ExampleQualityTests(unittest.TestCase):
    def test_style_rules_are_shared_by_generation_review_and_backfill(self):
        cands = [{"id": 1, "video": False, "title": "t", "desc": "d"}]
        for text in (nd.prompt(cands, "x", 4000, False, 5), nd.review_prompt(DATA, cands), we.prompt([["leader", "قائد"]])):
            self.assertIn("natural, idiomatic AMERICAN English", text)
            self.assertIn("NEVER childish, artificial, forced or odd", text)
        self.assertIn('"examples_en"', nd.review_prompt(DATA, cands))     # نفس استدعاء المراجعة: لا طلب إضافي

    def test_review_can_replace_an_awkward_example_with_matching_arabic(self):
        d = json.loads(json.dumps(DATA))
        _, summary = nd.apply_review(d, {"examples_en": {"deadlock": "Talks ended in a deadlock after three days."},
                                         "examples_ar": {"deadlock": "انتهت المحادثات بجمود بعد ثلاثة أيام."}})
        self.assertEqual(d["words"][0]["example_en"], "Talks ended in a deadlock after three days.")
        self.assertEqual(d["words"][0]["example_ar"], "انتهت المحادثات بجمود بعد ثلاثة أيام.")
        self.assertEqual(summary["corrections"], 1)

    def test_invalid_rewrites_are_rejected(self):
        for rev in ({"examples_en": {"deadlock": "Talks ended after three days."}, "examples_ar": {"deadlock": "عربي"}},      # بلا الكلمة
                    {"examples_en": {"deadlock": "Talks ended in a deadlock again."}},                                           # بلا عربية
                    {"examples_en": {"deadlock": "Deadlock!"}, "examples_ar": {"deadlock": "جمود"}},                              # قصيرة جدًا
                    {"examples_en": {"deadlock": " ".join(["deadlock"] * 15)}, "examples_ar": {"deadlock": "جمود"}}):             # طويلة
            d = json.loads(json.dumps(DATA))
            nd.apply_review(d, rev)
            self.assertEqual(d["words"][0]["example_en"], DATA["words"][0]["example_en"], rev)

    def test_todays_lesson_examples_are_valid_and_natural(self):
        L = json.loads((ROOT / "tests/fixtures/archive/2026-12-12.json").read_text(encoding="utf-8"))["levels"]["intermediate"]
        self.assertEqual(len(L["words"]), 20)
        banned = re.compile(r"\b(game|toy|toys|kids?|children|puppy|dog|cat)\b", re.I)
        for en, ar, ex, ex_ar in L["words"]:
            self.assertEqual(nd.example_errors({"en": en, "example_en": ex, "example_ar": ex_ar}), [], en)
            self.assertNotRegex(ex, banned, f"{en}: childish/forced example")
            self.assertRegex(ex_ar, r"[؀-ۿ]")


if __name__ == "__main__":
    unittest.main()
