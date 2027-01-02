"""بداية جديدة (1 يناير 2027): الأرشيف يبدأ من 1 يناير ولا يعود ما قبله، والقاموس والصوت وتقدّم المتعلم باقية، والنسخ الاحتياطية سليمة."""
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

START = "2027-01-01"


class ArchiveResetTests(unittest.TestCase):
    def test_no_lesson_before_start_is_in_site(self):
        keys = sorted(p.stem for p in (ROOT / "site/lessons").glob("20*.json"))
        self.assertTrue(all(k >= START for k in keys))        # لا شيء قبل 1 يناير (ويُضاف الجديد فقط)
        self.assertTrue(all(l["key"] >= START for l in bsd.load_lessons(allow_empty=True)))
        latest = json.loads((ROOT / "site/latest.json").read_text())["lesson"]
        self.assertEqual(latest, keys[-1] if keys else "")
        data = (ROOT / "site/lessons-data-intermediate.js").read_text(encoding="utf-8")
        for old in ("2026-12-16", "2026-12-19", "2026-12-20", "2026-12-25", "2026-12-30", "2026-11-", "2026-12-1"):
            self.assertNotIn(f'"{old}', data)                   # لا مفتاح درس قديم في بيانات الموقع المنشورة

    def test_every_new_lesson_has_exactly_two_stories(self):
        for l in bsd.load_lessons(allow_empty=True):
            self.assertEqual(len(bsd.view(l, "intermediate")["stories"]), 2)

    def test_config_start(self):
        self.assertEqual(json.loads((ROOT / "config/archive.json").read_text())["start"], START)

    def test_old_lessons_never_reappear_in_build(self):
        # الدليل الحقيقي: حتى لو أُعيد ملف قديم فإنه يُتجاهل
        ghost = bsd.LESSONS_DIR / "2026-12-10.json"
        shutil.copy(ROOT / "backups/pre-2026-12-16/lessons/2026-12-10.json", ghost)
        try:
            self.assertFalse(bsd.is_live_key("2026-12-10", bsd.LESSONS_DIR))
            self.assertNotIn("2026-12-10", [l["key"] for l in bsd.load_lessons(allow_empty=True)])
        finally:
            ghost.unlink()

    def test_backup_complete(self):
        names = {p.stem for p in (ROOT / "backups/pre-2026-12-16/lessons").glob("20*.json")}
        self.assertEqual(len(names), 20)
        self.assertIn("2026-11-18", names)
        self.assertTrue((ROOT / "backups/pre-2026-12-16/README.md").exists())

    def test_new_backup_has_the_four_removed_lessons_and_old_backup_untouched(self):
        names = {p.stem for p in (ROOT / "backups/pre-2026-12-20/lessons").glob("20*.json")}
        self.assertEqual(names, {"2026-12-16", "2026-12-17", "2026-12-18", "2026-12-19"})
        self.assertEqual(json.loads((ROOT / "backups/pre-2026-12-20/latest.json").read_text())["lesson"], "2026-12-19")
        self.assertEqual(len(list((ROOT / "backups/pre-2026-12-16/lessons").glob("20*.json"))), 20)

    def test_dec_2026_lessons_backed_up_and_cannot_reappear(self):
        names = {p.stem for p in (ROOT / "backups/pre-2027-01-01/lessons").glob("20*.json")}
        self.assertEqual(names, {f"2026-12-{d}" for d in range(20, 31)})
        self.assertEqual(json.loads((ROOT / "backups/pre-2027-01-01/latest.json").read_text())["lesson"], "2026-12-30")
        self.assertTrue((ROOT / "backups/pre-2027-01-01/README.md").exists())
        self.assertEqual({p.stem for p in (ROOT / "backups/pre-2026-12-20/lessons").glob("20*.json")}, {"2026-12-16", "2026-12-17", "2026-12-18", "2026-12-19"})
        ghost = bsd.LESSONS_DIR / "2026-12-30.json"
        shutil.copy(ROOT / "backups/pre-2027-01-01/lessons/2026-12-30.json", ghost)
        try:
            self.assertFalse(bsd.is_live_key("2026-12-30", bsd.LESSONS_DIR))
            self.assertNotIn("2026-12-30", [l["key"] for l in bsd.load_lessons(allow_empty=True)])
            self.assertNotEqual(bsd.build(bsd.LESSONS_DIR, Path(tempfile.mkdtemp()) / "lessons-data.js"), "2026-12-30")
        finally:
            ghost.unlink()

    def test_dictionary_keeps_every_word_meaning_of_the_removed_december_lessons(self):
        base = json.loads((ROOT / "site/lessons/_base-translations.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(base), 1634)
        for p in (ROOT / "backups/pre-2027-01-01/lessons").glob("20*.json"):
            for w in json.loads(p.read_text(encoding="utf-8"))["levels"]["intermediate"].get("translations", {}):
                self.assertIn(w.lower(), base)

    def test_removed_lessons_cannot_reappear_even_if_restored_by_mistake(self):
        ghost = bsd.LESSONS_DIR / "2026-12-19.json"
        shutil.copy(ROOT / "backups/pre-2026-12-20/lessons/2026-12-19.json", ghost)
        try:
            self.assertFalse(bsd.is_live_key("2026-12-19", bsd.LESSONS_DIR))
            self.assertNotIn("2026-12-19", [l["key"] for l in bsd.load_lessons(allow_empty=True)])
        finally:
            ghost.unlink()

    def test_empty_archive_builds_a_calm_empty_site_then_first_lesson_appears(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t) / "lessons"
            d.mkdir()
            (d / "_base-translations.json").write_text('{"word": "كلمة"}', encoding="utf-8")
            self.assertEqual(bsd.build(d, Path(t) / "lessons-data.js"), "")
            self.assertEqual(json.loads((Path(t) / "latest.json").read_text())["lesson"], "")
            for f in ("lessons-data.js", "lessons-data-beginner.js", "lessons-data-intermediate.js", "lessons-data-advanced.js"):
                txt = (Path(t) / f).read_text(encoding="utf-8")
                self.assertIn("const emptyArchive=true", txt)
                self.assertIn('"word":"كلمة"', txt)          # القاموس باقٍ
            js = f"""
global.document = {{body: {{innerHTML: ""}}}};
global.emptyArchive = true;
require({json.dumps(str(ROOT / 'site/empty.js'))});
console.log(document.body.innerHTML.includes("أول درس جديد"));
"""
            self.assertEqual(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout.strip(), "true")
        html = (ROOT / "site/index.html").read_text(encoding="utf-8")
        self.assertLess(html.index("level.js"), html.index("empty.js"))
        self.assertLess(html.index("empty.js"), html.index("app.js"))
        self.assertIn("empty.js", (ROOT / "site/sw.js").read_text(encoding="utf-8"))

    def test_word_audio_reuse_still_sees_recordings_of_archived_lessons(self):
        import word_audio
        sample = json.loads((ROOT / "backups/pre-2026-12-20/lessons/2026-12-19.json").read_text(encoding="utf-8"))
        v = word_audio.view_of(sample)
        rels = [r for r in ((v.get("audio") or {}).get("words") or []) if r]
        if rels:
            idx = word_audio.seed_index({})
            hit = [norm for norm in idx.values() if norm in rels]
            self.assertTrue(hit)

    def test_vocabulary_dictionary_preserved(self):
        base_path = ROOT / "site/lessons/_base-translations.json"
        base = json.loads(base_path.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(base), 1634)
        for p in (ROOT / "backups/pre-2026-12-20/lessons").glob("20*.json"):   # ترجمات الدروس المُزالة محفوظة في القاموس
            d = json.loads(p.read_text(encoding="utf-8"))
            for w, ar in d["levels"]["intermediate"].get("translations", {}).items():
                self.assertIn(w.lower(), base)
        merged = bsd.merged_translations(bsd.load_lessons(allow_empty=True), base_path)
        self.assertGreaterEqual(len(merged), 1306)

    def test_word_audio_ignores_old_lessons(self):
        import word_audio
        self.assertTrue(all(k >= START for k, _ in word_audio.personal_lessons()))   # لا أعمال صوت جديدة لدروس قديمة

    def test_progress_epoch_unchanged_so_this_reset_never_clears_browser_progress(self):
        self.assertIn('"2026-12-16-first-lesson"', (ROOT / "site/reset.js").read_text(encoding="utf-8"))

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
