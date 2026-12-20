"""إعادة ضبط المحتوى التعليمي (بداية الرحلة 16 ديسمبر 2026): الأرشيف يبدأ من 16 ديسمبر ولا يعود ما قبله، والتقدم يُصفَّر مرة واحدة، والمصروفات لا تُمس."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import build_site_data as bsd  # noqa: E402

START = "2026-12-16"


class ArchiveResetTests(unittest.TestCase):
    def test_only_first_day_lesson_in_site(self):
        keys = sorted(p.stem for p in (ROOT / "site/lessons").glob("20*.json"))
        self.assertEqual(keys[0], START)                      # أول درس في الأرشيف
        self.assertTrue(all(k >= START for k in keys))        # لا شيء قبله، ويُضاف بعده الجديد فقط
        self.assertTrue(all(l["key"] >= START for l in bsd.load_lessons()))
        self.assertEqual(json.loads((ROOT / "site/latest.json").read_text())["lesson"], keys[-1])

    def test_config_start(self):
        self.assertEqual(json.loads((ROOT / "config/archive.json").read_text())["start"], START)

    def test_old_lessons_never_reappear_in_build(self):
        # الدليل الحقيقي: حتى لو أُعيد ملف قديم فإنه يُتجاهل
        ghost = bsd.LESSONS_DIR / "2026-12-10.json"
        shutil.copy(ROOT / "backups/pre-2026-12-16/lessons/2026-12-10.json", ghost)
        try:
            self.assertFalse(bsd.is_live_key("2026-12-10", bsd.LESSONS_DIR))
            self.assertNotIn("2026-12-10", [l["key"] for l in bsd.load_lessons()])
        finally:
            ghost.unlink()

    def test_backup_complete(self):
        names = {p.stem for p in (ROOT / "backups/pre-2026-12-16/lessons").glob("20*.json")}
        self.assertEqual(len(names), 20)
        self.assertIn("2026-11-18", names)
        self.assertTrue((ROOT / "backups/pre-2026-12-16/README.md").exists())

    def test_vocabulary_dictionary_preserved(self):
        base_path = ROOT / "site/lessons/_base-translations.json"
        self.assertGreaterEqual(len(json.loads(base_path.read_text(encoding="utf-8"))), 1149)
        merged = bsd.merged_translations(bsd.load_lessons(), base_path)
        self.assertGreaterEqual(len(merged), 1149)

    def test_word_audio_ignores_old_lessons(self):
        import word_audio
        self.assertTrue(all(k >= START for k, _ in word_audio.personal_lessons()))

    def test_reset_js_clears_progress_once_and_keeps_preferences(self):
        js = f"""
const {{reset}} = require({json.dumps(str(ROOT / 'site/reset.js'))});
const m = new Map();
const st = {{get length(){{return m.size}}, key:i=>[...m.keys()][i], getItem:k=>m.has(k)?m.get(k):null, setItem:(k,v)=>m.set(k,String(v)), removeItem:k=>m.delete(k)}};
st.setItem("almodhesh-level","intermediate"); st.setItem("install-dismissed-until","99");
st.setItem("heard-2026-12-10","1"); st.setItem("custom-words-2026-12-10","[1]"); st.setItem("quiz-days","x"); st.setItem("story-words-2026-12-10","[]");
const first = reset(st);
st.setItem("custom-words-2026-12-16","[2]");  // تقدّم جديد بعد البداية
const second = reset(st);
console.log(JSON.stringify({{first, second, keys:[...m.keys()].sort()}}));
"""
        out = subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout
        r = json.loads(out)
        self.assertTrue(r["first"])
        self.assertFalse(r["second"])
        self.assertEqual(r["keys"], sorted(["almodhesh-level", "install-dismissed-until", "almodhesh-epoch", "custom-words-2026-12-16"]))

    def test_reset_registered_before_app_and_in_service_worker(self):
        html = (ROOT / "site/index.html").read_text(encoding="utf-8")
        self.assertLess(html.index("reset.js"), html.index("app.js"))
        self.assertIn("reset.js", (ROOT / "site/sw.js").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
