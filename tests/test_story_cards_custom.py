"""بطاقات الأخبار + الكلمات المضافة يدويًا: الربط بالخبر والتاريخ، الحفظ بعد إعادة التحميل، منع التكرار، التحديث الفوري، بلا صوت متصفح."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent / "site"

JS = r"""
const fs = require('fs'), vm = require('vm');
const code = fs.readFileSync(process.argv[1], 'utf8');
const storage = {};                                    // يُشارَك بين «تحميلين» للصفحة لاختبار الحفظ
const ls = { getItem: k => (k in storage ? storage[k] : null), setItem: (k, v) => { storage[k] = String(v); } };
function makeEl(tag) {
  const e = { tag, children: [], className: '', attrs: {}, textContent: '', disabled: false, _q: {} };
  e.cls = new Set();
  e.classList = { toggle: (c, on) => { on === undefined ? (e.cls.has(c) ? e.cls.delete(c) : e.cls.add(c)) : (on ? e.cls.add(c) : e.cls.delete(c)); }, contains: c => e.cls.has(c) };
  e.setAttribute = (k, v) => { e.attrs[k] = v; };
  e.append = (...c) => { e.children.push(...c); };
  e.replaceChildren = () => { e.children = []; e._q = {}; };
  e.after = n => { e._after = n; };
  e.insertBefore = n => { e.children.push(n); };
  Object.defineProperty(e, 'innerHTML', { set(v) { e._html = v; e._q = {}; }, get() { return e._html; } });
  e.querySelector = sel => { if (!e._q[sel]) { const n = makeEl('q'); n.sel = sel; e._q[sel] = n; } return e._q[sel]; };
  return e;
}
const WORDS = [['vote', 'تصويت', 'I vote every year.', 'أصوّت كل سنة.'], ['war', 'حرب', 'War is terrible.', 'الحرب فظيعة.'], ['border', 'حدود', 'The border is closed.', 'الحدود مغلقة.']];
const STORIES = [{ headline: 'Vote in the capital', summary: 'Voters back the war effort.', en: '' },
                 { headline: 'Border trade rises', summary: 'Officials welcome the sanctions relief.', en: '' },
                 { headline: 'Storm hits coast', summary: 'Thousands lose power during the storm.', en: '' }];

function load() {
  const controls = makeEl('div'), addBtn = makeEl('button');
  const played = [], spoken = [];
  const ctx = { localStorage: ls, document: { createElement: makeEl, querySelector: s => s === '.lesson-card .controls' ? controls : null,
      getElementById: id => id === 'addWordToCards' ? addBtn : null },
    lessons: { '2026-12-12': { words: WORDS } }, activeKey: '2026-12-12', current: 0, activeStories: STORIES,
    savedCustomWords: key => { try { return JSON.parse(ls.getItem('custom-words-' + key) || '[]'); } catch (e) { return []; } },
    playWord: (i, t, r) => played.push([i, t, r]), stopPlayback() {}, speechSynthesis: { speak: u => spoken.push(u) }, render() {} };
  // سلوك app.js الحالي عند الضغط على «أضف إلى الكروت» (حفظ الكلمة + منع التكرار مع كلمات الدرس والمضافة)
  addBtn.onclick = () => {
    const w = ctx.pending, tr = ctx.pendingTr; const lower = w.toLowerCase();
    const all = [...WORDS, ...ctx.savedCustomWords(ctx.activeKey)];
    if (all.some(x => x[0].toLowerCase() === lower)) return;
    const c = ctx.savedCustomWords(ctx.activeKey); c.push([w, tr]); ls.setItem('custom-words-' + ctx.activeKey, JSON.stringify(c));
  };
  ctx.window = ctx; vm.createContext(ctx); vm.runInContext(code, ctx);
  const host = controls._after;
  return { ctx, host, addBtn, played, spoken, btn: () => host.children[0], panel: () => host.children[1],
    add(word, tr) { ctx.pending = word; ctx.pendingTr = tr; addBtn.onclick(); } };
}
const res = {};
// الجلسة 1: خبر 1 (فهرس 0) ← كلمات الدرس vote + war فقط
let a = load();
res.initial = a.btn().textContent;
// إضافة كلمة من الخبر 1 (غير موجودة في الدرس): تظهر فورًا والزر والعدّاد يتحدثان والبطاقة مفتوحة
a.add('capital', 'عاصمة');
res.afterAdd = [a.btn().textContent, a.btn().attrs['aria-expanded'], a.host.children.length];     // لا تُفتح اللوحة تلقائيًا
a.btn().onclick();                                                                                   // فتحها يدويًا: البطاقة موجودة
res.openedLater = [a.panel()._html.includes('البطاقة 1 من 3'), a.panel().querySelector('.word-front strong').textContent];
a.panel().querySelector('.sc-next').onclick(); a.panel().querySelector('.sc-next').onclick();
res.lastCard = a.panel().querySelector('.word-front strong').textContent;
a.btn().onclick();                                                                                   // إغلاق
res.stored = JSON.parse(storage['story-words-2026-12-12']);
// تكرار: نفس الكلمة بحروف مختلفة، وكلمة من الدرس: لا بطاقة جديدة
a.add('CAPITAL', 'عاصمة'); a.add('vote', 'تصويت');
res.dups = [a.btn().textContent, JSON.parse(storage['story-words-2026-12-12']).length, JSON.parse(storage['custom-words-2026-12-12']).length];
// إضافة من الخبر 3 (فهرس 2) ← تُربط به لا بالخبر 1
a.ctx.current = 2; a.ctx.render(); a.add('coast', 'ساحل');
res.story3 = [a.btn().textContent];
// بلا صوت متصفح: صوت كلمة مضافة يمرّ عبر playWord (يلتقطه audio-only بتسجيل مطابق أو يعرض إشعارًا) ولا يستدعي speechSynthesis هنا
res.noBrowserVoice = a.spoken.length;
// الجلسة 2 (إعادة تحميل): الارتباط محفوظ
let b = load();
res.reload1 = b.btn().textContent;                       // الخبر 1: 2 + capital
b.btn().onclick(); b.panel(); res.reloadCards = [];
for (let i = 0; i < 3; i++) { res.reloadCards.push(b.panel().querySelector('.word-front strong').textContent); b.panel().querySelector('.sc-next').onclick(); }
b.ctx.current = 1; b.ctx.render(); res.reload2 = b.btn().textContent;      // الخبر 2: border فقط
b.ctx.current = 2; b.ctx.render(); res.reload3 = b.btn().textContent;      // الخبر 3: coast (+ لا شيء من الدرس)
// كلمة مضافة سابقًا بلا ارتباط محفوظ: تُربط فقط إذا وردت في خبر واحد بالضبط
storage['custom-words-2026-12-12'] = JSON.stringify([['capital', 'عاصمة'], ['coast', 'ساحل'], ['relief', 'تخفيف'], ['the', 'أل'], ['storm', 'عاصفة'], ['zebra', 'حمار وحشي']]);
delete storage['story-words-2026-12-12'];
let c = load();
const seen = [];
for (let s = 0; s < 3; s++) { c.ctx.current = s; c.ctx.render(); seen.push(c.btn().textContent); }
res.legacy = seen;
// صوت وبطاقة كلمة مضافة: الأمام الكلمة فقط (لا مثال) والخلف المعنى
c.ctx.current = 0; c.ctx.render(); c.btn().onclick();
const cap = () => { for (let i = 0; i < 4; i++) { if (c.panel().querySelector('.word-front strong').textContent === 'capital') return true; c.panel().querySelector('.sc-next').onclick(); } return false; };
res.capShown = cap();
res.capFront = c.panel().querySelector('.word-front').children.length;
c.panel().querySelector('.sc-slow').onclick(); c.panel().querySelector('.sc-normal').onclick();
res.capAudio = c.played;
console.log(JSON.stringify(res));
"""

PURE = r"""
const {cardsForStory} = require(process.argv[1]);
const W = [['vote','a','x','y']];
const S = [{en:'The vote counts'}, {en:'A vote on trade'}];
const r = cardsForStory(S, 0, W, [['vote','dup'],['trade','تجارة'],['trade2','x']], [{en:'trade', story: 0}]);
console.log(JSON.stringify(r.map(c => [c.word[0], c.custom, c.index])));
"""


def run(js, *args):
    out = subprocess.run(["node", "-e", js, *args], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


@unittest.skipUnless(shutil.which("node"), "node غير متوفر")
class CustomWordTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = run(JS, str(SITE / "story-cards.js"))

    def test_button_counts_start_with_lesson_words_only(self):
        self.assertEqual(self.r["initial"], "🃏 Flashcards – بطاقات الكلمات (2)")

    def test_added_word_updates_counter_without_opening_the_panel(self):
        self.assertEqual(self.r["afterAdd"], ["🃏 Flashcards – بطاقات الكلمات (3)", "false", 1])
        self.assertEqual(self.r["openedLater"], [True, "vote"])
        self.assertEqual(self.r["lastCard"], "capital")

    def test_association_saved_with_story_and_lesson_date(self):
        self.assertEqual(self.r["stored"], [{"en": "capital", "story": 0, "date": "2026-12-12"}])

    def test_duplicates_are_prevented(self):
        self.assertEqual(self.r["dups"], ["🃏 Flashcards – بطاقات الكلمات (3)", 1, 1])   # لا بطاقة ولا ارتباط ولا كلمة مخزنة إضافية

    def test_word_added_in_story_three_belongs_only_to_story_three(self):
        self.assertEqual(self.r["story3"], ["🃏 Flashcards – بطاقات الكلمات (1)"])

    def test_persistence_after_reload(self):
        self.assertEqual(self.r["reload1"], "🃏 Flashcards – بطاقات الكلمات (3)")
        self.assertEqual(self.r["reloadCards"], ["vote", "war", "capital"])        # الأصلية أولًا ثم المضافة، دون استبدال
        self.assertEqual(self.r["reload2"], "🃏 Flashcards – بطاقات الكلمات (1)")  # border فقط
        self.assertEqual(self.r["reload3"], "🃏 Flashcards – بطاقات الكلمات (1)")  # coast فقط

    def test_legacy_words_link_only_when_unambiguous(self):
        # الخبر 1: capital (واردة في خبر واحد) + vote + war | الخبر 2: border + relief | الخبر 3: coast + storm
        counts = [int(x.split("(")[1].rstrip(")")) for x in self.r["legacy"]]
        self.assertEqual(counts, [3, 2, 2])           # 'the' و'zebra' بلا ارتباط موثوق فلا تظهر في أي خبر

    def test_custom_card_front_has_word_only_and_audio_buttons_reuse_play_word(self):
        self.assertTrue(self.r["capShown"])
        self.assertEqual(self.r["capFront"], 0)       # لا مثال مختلق
        self.assertEqual([x[2] for x in self.r["capAudio"]], [0.65, 1])
        self.assertEqual(self.r["noBrowserVoice"], 0)

    def test_pure_cards_dedupe_and_respect_links(self):
        out = run(PURE, str(SITE / "story-cards.js"))
        self.assertEqual(out, [["vote", False, 0], ["trade", True, 2]])             # 'vote' المكررة تُتجاهل، 'trade' مرتبطة بالخبر 0

    def test_no_browser_voice_or_network_in_source(self):
        src = (SITE / "story-cards.js").read_text(encoding="utf-8")
        for bad in ("fetch(", "XMLHttpRequest", "speechSynthesis.speak", "new SpeechSynthesisUtterance"):
            self.assertNotIn(bad, src)


if __name__ == "__main__":
    unittest.main()
