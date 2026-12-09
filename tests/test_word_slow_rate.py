"""زر «بطيء جداً» في بطاقة الكلمة: سرعة 0.65 (بدل 0.10)، وزر «استمع» 0.78 كما هو."""
import re
import unittest
from pathlib import Path

APP = (Path(__file__).resolve().parent.parent / "site" / "app.js").read_text(encoding="utf-8")


class WordRateTests(unittest.TestCase):
    def test_rates(self):
        self.assertIn('slow-word").onclick=()=>playWord(wordIndex,en,.65)', APP)
        self.assertIn('speak-word").onclick=()=>playWord(wordIndex,en,.78)', APP)
        self.assertIsNone(re.search(r"slow-word\"\)\.onclick=\(\)=>playWord\(wordIndex,en,\.10\)", APP))


if __name__ == "__main__":
    unittest.main()
