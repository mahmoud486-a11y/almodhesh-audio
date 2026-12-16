"""أمثلة الكلمات: توليد مجاني فقط، تحقق صارم، لا تغيير غير إضافة عنصرين لكل كلمة، وعرضها تحت الكلمة في البطاقة."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hermetic  # noqa: E402,F401
import daily_lesson as dl  # noqa: E402
import news_lesson as nl  # noqa: E402
import word_examples as we  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


class ExampleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.path = self.tmp / "2026-12-08.json"
        d = json.loads((ROOT / "tests/fixtures/archive/2026-12-08.json").read_text(encoding="utf-8"))
        for v in (d, d["levels"]["intermediate"]):
            v["words"] = [w[:2] for w in v["words"]]
        self.path.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        self.words = d["words"]

    def answer(self, broken=None):
        ex = [{"en": w[0], "example_en": f"I use {w[0]} every day.", "example_ar": "أستخدمها كل يوم."} for w in self.words]
        if broken is not None:
            ex[broken]["example_en"] = "This sentence misses it."
        return {"examples": ex}

    def test_adds_two_fields_and_changes_nothing_else(self):
        before = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(we.add_examples(self.path, "k", lambda t, k, **kw: self.answer()), 20)
        after = json.loads(self.path.read_text(encoding="utf-8"))
        for v in (after, after["levels"]["intermediate"]):
            self.assertTrue(all(len(w) == 4 and w[0] in w[2].lower() for w in v["words"]))
            self.assertEqual([w[:2] for w in v["words"]], [w[:2] for w in before["words"]])
        after["words"] = before["words"]; after["levels"]["intermediate"]["words"] = before["levels"]["intermediate"]["words"]
        self.assertEqual(after, before)
        self.assertEqual(we.add_examples(self.path, "k", lambda *a, **k: self.fail("already done")), 0)

    def test_invalid_examples_rejected_and_next_free_model_tried(self):
        used = []
        def gem(t, k, models=None):
            used.append(models[0])
            return self.answer(broken=3) if len(used) == 1 else self.answer()
        self.assertEqual(we.add_examples(self.path, "k", gem), 20)
        self.assertEqual(len(used), 2)
        with self.assertRaises(nl.Stop):
            self.setUp()
            we.add_examples(self.path, "k", lambda t, k, **kw: self.answer(broken=0))

    def test_card_shows_example_under_word_without_new_fonts_or_colors(self):
        app = (ROOT / "site" / "app.js").read_text(encoding="utf-8")
        self.assertIn('<strong>${en}</strong>${example}', app)
        self.assertIn('word-example-ar', app)
        css = (ROOT / "site" / "enhancements.css").read_text(encoding="utf-8").split("جملة بسيطة تحت الكلمة")[1]
        self.assertNotRegex(css, r"font-family|#[0-9a-fA-F]{3,6}")

    def test_workflow_is_free_only(self):
        wf = (ROOT / ".github" / "workflows" / "word-examples.yml").read_text(encoding="utf-8")
        self.assertIn("GEMINI_API_KEY", wf)
        for bad in ("ELEVENLABS", "ANTHROPIC"):
            self.assertNotIn(bad, wf)


if __name__ == "__main__":
    unittest.main()
