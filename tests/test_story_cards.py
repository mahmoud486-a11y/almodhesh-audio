"""بطاقات كلمات الخبر: كل خبر يعرض كلمات نصّه فقط، قلب البطاقة، السابق/التالي والعدّاد، وإعادة الضبط عند تبديل الخبر."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"

MATCH_JS = r"""
const {wordsForStory, occurs} = require(process.argv[1]);
const fs = require('fs'); const out = {};
for (const f of fs.readdirSync(process.argv[2]).filter(f => /^\d{4}-\d{2}-\d{2}\.json$/.test(f)).sort()) {
  const d = JSON.parse(fs.readFileSync(process.argv[2] + '/' + f));
  const L = (d.levels && (d.levels.intermediate || Object.values(d.levels)[0])) || d;
  if (!L.stories || !L.words) continue;
  out[f] = L.stories.map(s => wordsForStory(s, L.words).map(x => [x.index, x.word[0]]));
}
out.unit = [occurs('vote', 'The votes were counted'), occurs('war', 'Warning signs'), occurs('far-right', 'A far-right party'),
            occurs('prime minister', 'The prime minister said'), occurs('sanction', 'new sanctions imposed'), occurs('rate', 'a celebrate day')];
console.log(JSON.stringify(out));
"""

UI_JS = r"""
const fs = require('fs'), vm = require('vm');
const code = fs.readFileSync(process.argv[1], 'utf8');
// DOM مصغّر يكفي لتشغيل الواجهة
function El(tag) { return { tag, children: [], cls: new Set(), attrs: {}, _html: '', textContent: '', disabled: false,
  classList: { toggle: (c, on) => { on ? this_.cls.add(c) : this_.cls.delete(c) }, add() {}, remove() {} } }; }
const els = {};
function makeEl(tag) {
  const e = { tag, children: [], className: '', attrs: {}, textContent: '', disabled: false, _q: {} };
  e.cls = new Set();
  e.classList = { toggle: (c, on) => { on === undefined ? (e.cls.has(c) ? e.cls.delete(c) : e.cls.add(c)) : (on ? e.cls.add(c) : e.cls.delete(c)); }, contains: c => e.cls.has(c) };
  e.setAttribute = (k, v) => { e.attrs[k] = v; };
  e.append = (...c) => { e.children.push(...c); };
  e.replaceChildren = () => { e.children = []; e._q = {}; };
  e.after = n => { e._after = n; };
  e.insertBefore = (n, ref) => { e.children.push(n); };
  Object.defineProperty(e, 'innerHTML', { set(v) { e._html = v; e._q = {}; }, get() { return e._html; } });
  e.querySelector = sel => {
    if (!e._q[sel]) { const n = makeEl('q'); n.sel = sel; e._q[sel] = n; if (sel === '.word') n.cls = new Set(); }
    return e._q[sel];
  };
  return e;
}
const controls = makeEl('div');
const doc = { createElement: makeEl, getElementById: () => null, querySelector: s => s === '.lesson-card .controls' ? controls : null };
const played = [], stops = [];
const lessonsData = { k: { words: [['vote', 'تصويت', 'I vote every year.', 'أصوّت كل سنة.'], ['war', 'حرب', 'War is terrible.', 'الحرب فظيعة.'], ['border', 'حدود'], ['trade', 'تجارة']] } };
const ctx = { document: doc, lessons: lessonsData, activeKey: 'k', current: 0,
  activeStories: [{ headline: 'Vote in the capital', summary: 'Voters back the war effort.', en: '' }, { headline: 'Border trade rises', summary: 'Officials cheer.', en: '' }],
  playWord: (i, t, r) => played.push([i, t, r]), stopPlayback: () => stops.push(1), renderCalls: 0,
  render() { ctx.renderCalls++; } };
ctx.window = ctx; vm.createContext(ctx); vm.runInContext(code, ctx);
const host = controls._after; const res = {};
const btn = () => host.children[0], panel = () => host.children[1];
res.initial = [btn().textContent, btn().disabled, host.children.length];       // لا لوحة قبل الضغط
btn().onclick();
res.opened = [btn().attrs['aria-expanded'], panel().querySelector('.word-counter') && panel()._html.includes('البطاقة 1 من 2')];
res.front = panel().querySelector('.word-front strong').textContent;
const fr = () => panel().querySelector('.word-front').children;
res.example = fr().map(n => [n.className, n.textContent]);
res.backExample = panel().querySelector('.word-back').children.map(n => [n.className, n.textContent]);
res.backMeaning = panel().querySelector('.word-back span').textContent;
const card = () => panel().querySelector('.word');
card().onclick(); res.flipped = card().cls.has('open');
panel().querySelector('.sc-next').onclick(); res.afterNext = [panel()._html.includes('البطاقة 2 من 2'), panel().querySelector('.word-front strong').textContent, card().cls.has('open')];
panel().querySelector('.sc-slow').onclick(); panel().querySelector('.sc-normal').onclick(); res.audio = [played[0], played[1]];
panel().querySelector('.sc-next').onclick(); res.wrap = panel()._html.includes('البطاقة 1 من 2');
card().onclick(); panel().querySelector('.sc-prev').onclick(); res.prevWrap = panel()._html.includes('البطاقة 2 من 2'); res.prevFront = card().cls.has('open');
// تبديل الخبر: الجلسة تُصفَّر والكلمات تتغير
ctx.current = 1; ctx.render();
res.switched = [btn().textContent, btn().attrs['aria-expanded'], host.children.length];
btn().onclick(); res.story2 = [panel()._html.includes('البطاقة 1 من 2'), panel().querySelector('.word-front strong').textContent];
res.noExample = panel().querySelector('.word-front').children.length; panel().querySelector('.sc-slow').onclick(); res.audio2 = played[2];
// خبر بلا كلمات: الزر معطّل
ctx.activeStories.push({ headline: 'Nothing here', summary: 'Zzz.', en: '' }); ctx.current = 2; ctx.render();
res.empty = [btn().disabled, btn().textContent];
// كلمة مضافة يدويًا (خارج كلمات الدرس) لا تظهر: activeWords لا يُستخدم
res.stops = stops.length;
console.log(JSON.stringify(res));
"""


def node(js, *args):
    out = subprocess.run(["node", "-e", js, *args], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


@unittest.skipUnless(shutil.which("node"), "node غير متوفر")
class StoryCardsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.match = node(MATCH_JS, str(SITE / "story-cards.js"), str(SITE / "lessons"))
        cls.ui = node(UI_JS, str(SITE / "story-cards.js"))

    def test_unit_matching_is_whole_word(self):
        # vote~votes نعم | war~Warning لا | far-right نعم | عبارة نعم | sanction~sanctions نعم | rate~celebrate لا
        self.assertEqual(self.match["unit"], [True, False, True, True, True, False])

    def test_every_story_shows_only_words_that_occur_in_its_text(self):
        import re
        for f in sorted(SITE.joinpath("lessons").glob("20*.json")):
            d = json.loads(f.read_text(encoding="utf-8"))
            L = (d.get("levels") or {}).get("intermediate") or (list((d.get("levels") or {}).values()) or [d])[0]
            if not L.get("stories") or not L.get("words"):
                continue
            for i, s in enumerate(L["stories"]):
                text = (f'{s["headline"]} {s["summary"]}' if s.get("headline") and s.get("summary") else s["en"]).lower()
                for idx, en in self.match[f.name][i]:
                    self.assertEqual(L["words"][idx][0], en)
                    self.assertRegex(text, r"\b" + re.escape(en.lower().split()[0][:max(3, len(en) - 3)]), f"{f.name} story {i + 1}: {en}")
                    # ولا تظهر كلمة في خبر لا ترد فيه (ترد بصيغة قريبة على الأقل)

    def test_no_word_outside_story_text_is_listed(self):
        import re
        for f in sorted(SITE.joinpath("lessons").glob("20*.json")):
            d = json.loads(f.read_text(encoding="utf-8"))
            L = (d.get("levels") or {}).get("intermediate") or (list((d.get("levels") or {}).values()) or [d])[0]
            if not L.get("stories") or not L.get("words"):
                continue
            for i, s in enumerate(L["stories"]):
                text = (f'{s["headline"]} {s["summary"]}' if s.get("headline") and s.get("summary") else s["en"]).lower()
                shown = {idx for idx, _ in self.match[f.name][i]}
                for idx, w in enumerate(L["words"]):
                    exact = re.search(r"\b" + re.escape(w[0].lower()) + r"\b", text)
                    if exact:
                        self.assertIn(idx, shown, f"{f.name} story {i + 1}: {w[0]} occurs but is not shown")

    def test_personal_lessons_distribute_all_twenty_words(self):
        for name, stories in self.match.items():
            if name == "unit" or name < "2026-12-08":
                continue
            covered = {idx for lst in stories for idx, _ in lst}
            self.assertEqual(covered, set(range(20)), name)
            self.assertTrue(all(lst for lst in stories), f"{name}: story without words")

    def test_card_rule_matches_hyphen_compounds_and_possessives_and_python_validator_agrees(self):
        import sys
        sys.path.insert(0, str(ROOT / "scripts"))
        import news_daily as nd
        cases = [("nuclear", "Iran’s nuclear-armed rival"), ("armed", "a nuclear-armed rival"), ("minister’s", "The minister said"),
                 ("minister's", "the minister’s office"), ("rate", "a celebrate day"), ("far-right", "A far-right party"),
                 ("prime minister", "The prime minister said"), ("vote", "The votes were counted"), ("war", "Warning signs")]
        js = "const {occurs}=require(process.argv[1]);console.log(JSON.stringify(JSON.parse(process.argv[2]).map(([w,t])=>occurs(w,t))))"
        out = subprocess.run(["node", "-e", js, str(SITE / "story-cards.js"), json.dumps(cases)], capture_output=True, text=True, check=True).stdout
        got = json.loads(out)
        self.assertEqual(got, [nd.occurs(w, t) for w, t in cases])        # المنطق نفسه في الواجهة وفي التحقق قبل النشر
        self.assertEqual(got[:5], [True, True, True, True, False])

    def test_ui_flip_navigation_counter_and_audio(self):
        u = self.ui
        self.assertEqual(u["initial"], ["🃏 Flashcards – بطاقات الكلمات (2)", False, 1])
        self.assertEqual(u["opened"], ["true", True])
        self.assertEqual(u["front"], "vote")
        self.assertTrue(u["flipped"])
        self.assertEqual(u["afterNext"], [True, "war", False])         # البطاقة التالية تبدأ بوجهها الإنجليزي
        self.assertEqual(u["audio"], [[1, "war", 0.65], [1, "war", 1]])   # بطيء 0.65 وعادي 1.0، فهرس الكلمة في قائمة الدرس
        self.assertEqual(u["example"], [["word-example", "I vote every year."]])          # الأمام: إنجليزي فقط، بلا عربية
        self.assertEqual(u["backExample"], [["word-example-ar", "أصوّت كل سنة."]])       # الخلف: ترجمة الجملة
        self.assertEqual(u["backMeaning"], "تصويت")                                      # وأيضًا معنى الكلمة
        self.assertTrue(u["wrap"] and u["prevWrap"])
        self.assertFalse(u["prevFront"])                                 # التنقل بالسابق يبدأ دائمًا بالوجه الإنجليزي

    def test_session_resets_and_story_two_has_only_its_words(self):
        u = self.ui
        self.assertEqual(u["switched"], ["🃏 Flashcards – بطاقات الكلمات (2)", "false", 1])   # طُوِيت اللوحة
        self.assertEqual(u["story2"], [True, "border"])
        self.assertEqual(u["audio2"], [2, "border", 0.65])
        self.assertEqual(u["noExample"], 0)                              # كلمة بلا مثال محفوظ: لا يُختلق مثال
        self.assertEqual(u["empty"][0], True)

    def test_personal_lessons_have_examples_for_every_story_word(self):
        for f in sorted(SITE.joinpath("lessons").glob("2026-12-*.json")):
            if f.stem < "2026-12-08":
                continue
            L = json.loads(f.read_text(encoding="utf-8"))["levels"]["intermediate"]
            for w in L["words"]:
                self.assertTrue(len(w) >= 4 and w[2] and w[3], f"{f.name}: {w[0]} has no example")
                self.assertIn(w[0].lower(), w[2].lower())

    def test_wiring_and_no_new_costs(self):
        html = (SITE / "index.html").read_text(encoding="utf-8")
        self.assertIn('<script src="story-cards.js"></script>', html)
        self.assertLess(html.index("story-controls.js"), html.index("story-cards.js"))
        sw = (SITE / "sw.js").read_text(encoding="utf-8")
        self.assertIn('"story-cards.js"', sw)
        src = (SITE / "story-cards.js").read_text(encoding="utf-8")
        for bad in ("fetch(", "XMLHttpRequest", "speechSynthesis", "api."):
            self.assertNotIn(bad, src)


if __name__ == "__main__":
    unittest.main()
