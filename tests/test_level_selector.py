"""مبدّل المستوى: الدروس الشخصية (من 2026-12-08) بلا تبويبات وبمستوى B1–B2 دائمًا؛ الأرشيف يحتفظ بالمستويات الثلاثة."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent / "site"

JS = r"""
const fs = require('fs'), vm = require('vm');
const code = fs.readFileSync(process.argv[1], 'utf8');
function run(saved, key, multi) {
  let ready; const bar = {style: {}, children: [], setAttribute() {}, querySelectorAll() { return []; }};
  const stat = {textContent: 'المستوى A2–B1', className: ''};
  const el = () => ({innerHTML: '', parentElement: null, textContent: '', children: [], replaceChildren() {}, append() {}});
  const doc = {write() {}, addEventListener(e, f) { if (e === 'DOMContentLoaded') ready = f; },
    createElement() { return bar; }, getElementById: () => null,
    querySelector: s => s === 'main' ? {prepend() {}} : null, querySelectorAll: s => s === '.stats span' ? [stat] : []};
  const ctx = {document: doc, window: {}, localStorage: {getItem: k => k === 'almodhesh-level' ? saved : null, setItem() {}},
    sessionStorage: {getItem: () => null, setItem() {}, removeItem() {}}, location: {reload() {}}, activeKey: key,
    activeStories: [1,2,3,4,5], lessons: {[key]: multi ? {exercises: [1]} : {}}, loadLesson() {}, stopPlayback() {}, render() {}, current: 0};
  ctx.window = ctx; vm.createContext(ctx); vm.runInContext(code, ctx); ready();
  return {display: bar.style.display, label: stat.textContent, level: ctx.almodheshLevel};
}
const out = {};
for (const saved of ['beginner', 'advanced', 'intermediate']) {
  out['new-' + saved] = run(saved, '2026-12-08', true);
  out['next-' + saved] = run(saved, '2026-12-09', true);
  out['old-' + saved] = run(saved, '2026-12-01', true);
}
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("node"), "node غير متوفر")
class LevelSelectorTests(unittest.TestCase):
    def test_personal_vs_archive(self):
        res = json.loads(subprocess.run(["node", "-e", JS, str(SITE / "level.js")], capture_output=True, text=True, check=True).stdout)
        for saved in ("beginner", "advanced", "intermediate"):
            for key in ("new", "next"):
                r = res[f"{key}-{saved}"]
                self.assertEqual(r["display"], "none", (key, saved))   # التبويبات مخفية
                self.assertIn("B1–B2", r["label"], (key, saved))        # دائمًا B1–B2
            old = res[f"old-{saved}"]
            self.assertEqual(old["display"], "", saved)                 # الأرشيف: التبويبات ظاهرة
        self.assertIn("A1–A2", res["old-beginner"]["label"])
        self.assertIn("C1–C2", res["old-advanced"]["label"])
        self.assertIn("B1–B2", res["old-intermediate"]["label"])

    def test_intermediate_is_the_only_active_level_without_legacy_lessons_and_empty_page_is_clean(self):
        src = (SITE / "level.js").read_text(encoding="utf-8")
        self.assertIn('level = "intermediate"', src)
        self.assertIn("if (!legacy && level !== \"intermediate\")", src)       # مستوى محفوظ قديم (مثل C1–C2) لا يبقى مميّزًا
        self.assertIn("if (empty) { bar.style.display = \"none\"; return; }", src)   # لا مبدّل مستويات في صفحة الأرشيف الفارغ
        self.assertIn('n === 2', src)                                             # نصوص «ستة أخبار» تصبح «خبران»
        empty = (SITE / "empty.js").read_text(encoding="utf-8")
        self.assertIn("بخبرين يوميًا", empty)
        self.assertNotIn("ثلاثة", empty)

    def test_daily_generation_uses_only_the_intermediate_level(self):
        import sys
        sys.path.insert(0, str(SITE.parent / "scripts"))
        import news_lesson as nl
        self.assertEqual(nl.LEVEL, "intermediate")
        text = (SITE.parent / "scripts/news_daily.py").read_text(encoding="utf-8")
        self.assertIn('"default_level": nl.LEVEL, "levels": {nl.LEVEL: view}', text)   # مستوى واحد في الملف المُولَّد


if __name__ == "__main__":
    unittest.main()
