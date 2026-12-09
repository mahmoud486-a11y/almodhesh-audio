"""عرض العنوان منفصلًا فوق الملخص (إنجليزي وعربي) مع بقاء الكلمات قابلة للنقر؛ والدروس القديمة كما هي."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent / "site"

JS = r"""
const fs = require('fs'), vm = require('vm');
const line = fs.readFileSync(process.argv[1], 'utf8').split('\n').find(l => l.startsWith('function render()'));
class El { constructor(t) { this.tag = t; this.kids = []; this.className = ''; this.textContent = ''; this.classList = {toggle() {}}; }
  replaceChildren() { this.kids = []; this.textContent = ''; } append(...k) { this.kids.push(...k); }
  set hidden(v) {} get hidden() { return false; } }
const els = {};
const $ = s => els[s] || (els[s] = new El(s));
const document = {createElement: t => new El(t), createTextNode: t => ({text: t}), querySelectorAll: () => []};
const ctx = {$, document, current: 0, activeStories: [], chooseWord() {}};
vm.createContext(ctx); vm.runInContext(line + '; this.render = render;', ctx);
const flat = e => e.kids.map(k => (k.kids && k.kids.length) ? flat(k) : (k.text || k.textContent || '')).join('');
const run = story => { ctx.activeStories = [story]; ctx.render(); return {
  en: els['#english'].kids.map(k => k.className || 'text'), enText: flat(els['#english']).trim(),
  ar: els['#arabic'].kids.map(k => k.className || 'text'), arText: els['#arabic'].textContent || flat(els['#arabic']) }; };
const out = {
  new: run({topic: 't', headline: 'Own headline here', summary: 'Two sentences. Right here.', headline_ar: 'عنوان', summary_ar: 'ملخص', en: 'Own headline here. Two sentences. Right here.', ar: 'عنوان. ملخص', source: 's', url: 'u'}),
  old: run({topic: 't', en: 'Plain old sentence.', ar: 'جملة قديمة', source: 's', url: 'u'})
};
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("node"), "node غير متوفر")
class HeadlineDisplayTests(unittest.TestCase):
    def test_separate_blocks_and_old_lessons_unchanged(self):
        r = json.loads(subprocess.run(["node", "-e", JS, str(SITE / "app.js")], capture_output=True, text=True, check=True).stdout)
        self.assertEqual(r["new"]["en"], ["story-headline", "story-summary"])
        self.assertEqual(r["new"]["ar"], ["story-headline-ar", "story-summary-ar"])
        self.assertIn("Own headline here", r["new"]["enText"])
        self.assertEqual(r["old"]["en"].count("story-headline"), 0)  # الدروس القديمة: نص واحد كما كان
        self.assertEqual(r["old"]["arText"], "جملة قديمة")

    def test_css_only_adds_block_layout(self):
        css = (SITE / "enhancements.css").read_text(encoding="utf-8")
        self.assertRegex(css, r"\.story-headline,\.story-summary\{display:block\}")
        self.assertNotRegex(css.split("العنوان منفصل")[1], r"font-family|#[0-9a-fA-F]{3,6}")  # لا خط ولا لون جديد


if __name__ == "__main__":
    unittest.main()
