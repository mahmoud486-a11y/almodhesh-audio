"""نفس الكلمة في أخبار مختلفة: ارتباط لكل خبر، منع التكرار داخل الخبر، حفظ الكلمات القديمة، ومعنى/مثال كل خبر."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

JS = r"""
const {cardsForStory, planAdd, withContext} = require(process.argv[1]);
const S = [{en:'The bank of the river flooded'}, {en:'A central bank raised rates'}, {en:'Rain fell on the coast'}];
const W = [['vote','تصويت','e','a']];
const store = {lessons:{d:{'0':{bank:{m:'ضفة',e:'We sat on the river bank.',a:'جلسنا على ضفة النهر.'}}, '1':{bank:{m:'مصرف',e:'The bank opens at nine.',a:'يفتح المصرف.'}}}}};
const r = {};
const names = (story, custom, links) => cardsForStory(S, story, W, custom, links).map(c => [c.word[0], c.custom, c.index]);
// كلمة مرتبطة بخبرين: تظهر فيهما فقط، وفهرس الصوت نفسه
const custom = [['bank', 'ضفة'], ['coast', 'ساحل']];
const links = [{en:'bank', story:0, date:'d'}, {en:'bank', story:1, date:'d', m:'مصرف'}];
r.s0 = names(0, custom, links); r.s1 = names(1, custom, links); r.s2 = names(2, custom, links);
// كل خبر يعرض معناه ومثاله
r.ctx0 = withContext(store, 'd', 0, ['bank','ضفة']); r.ctx1 = withContext(store, 'd', 1, ['bank','ضفة']);
r.fallback = withContext(store, 'd', 2, ['bank','ضفة'], 'بنك'); r.noFallback = withContext(null, 'd', 2, ['bank','ضفة']);
// planAdd: كلمة مضافة في خبر 0 ← خبر 1: ارتباط جديد بلا إدخال مكرر
const base = {word:'bank', translation:'مصرف', lessonWords:W, customWords:custom, stories:S, story:1, date:'d', links:[{en:'bank',story:0,date:'d'}], listKeys:[]};
r.addOther = planAdd(base);
r.sameStory = planAdd({...base, story:0, listKeys:['bank']});                       // نفس الخبر: تكرار ← السلوك الأصلي (رسالة «موجودة»)
r.lessonWord = planAdd({...base, word:'vote'});                                       // كلمة الدرس تظهر أصلًا
r.brandNew = planAdd({...base, word:'storm'});                                        // كلمة جديدة: المسار الأصلي
// قديمة بلا ارتباط ترد في خبر واحد (0): نثبّت ارتباطها قبل إضافة الخبر الثاني
r.legacy = planAdd({...base, word:'coast', translation:'ساحل ثانٍ', links:[], story:1});
// كلمة قديمة بلا ارتباط ترد في خبرين: لا نخمّن لها بيتًا
r.ambiguous = names(0, [['bank','ضفة']], []);
console.log(JSON.stringify(r));
"""


@unittest.skipUnless(shutil.which("node"), "node غير متوفر")
class MultiStoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = json.loads(subprocess.run(["node", "-e", JS, str(ROOT / "site/story-cards.js")], capture_output=True, text=True, check=True).stdout)

    def test_word_shows_only_in_its_linked_stories_with_same_audio_index(self):
        r = self.r
        self.assertEqual(r["s0"], [["bank", True, 1]])
        self.assertEqual(r["s1"], [["bank", True, 1]])             # الفهرس نفسه: تسجيل النطق نفسه لا يُكرَّر
        self.assertEqual(r["s2"], [["coast", True, 2]])
        self.assertNotIn("bank", [c[0] for c in r["s2"]])

    def test_each_story_has_its_own_meaning_and_example(self):
        r = self.r
        self.assertEqual(r["ctx0"], ["bank", "ضفة", "We sat on the river bank.", "جلسنا على ضفة النهر."])
        self.assertEqual(r["ctx1"], ["bank", "مصرف", "The bank opens at nine.", "يفتح المصرف."])
        self.assertEqual(r["fallback"], ["bank", "بنك"])           # معنى حُفظ عند الإضافة إن لم يتوفر سياق
        self.assertEqual(r["noFallback"], ["bank", "ضفة"])

    def test_adding_to_another_story_creates_link_only(self):
        r = self.r["addOther"]
        self.assertEqual(r["mode"], "link")
        self.assertEqual(r["links"], [{"en": "bank", "story": 0, "date": "d"}, {"en": "bank", "story": 1, "date": "d", "m": "مصرف"}])

    def test_same_story_lesson_word_and_new_word_use_original_flow(self):
        self.assertEqual(self.r["sameStory"]["mode"], "original")
        self.assertEqual(self.r["lessonWord"]["mode"], "original")
        self.assertEqual(self.r["brandNew"]["mode"], "original")

    def test_legacy_word_keeps_its_original_story_when_second_story_added(self):
        links = self.r["legacy"]["links"]
        self.assertEqual([(l["story"]) for l in links], [2, 1])    # الخبر الأصلي المستنتج ثُبّت أولًا
        self.assertNotIn("m", links[0])

    def test_ambiguous_legacy_not_guessed(self):
        self.assertEqual(self.r["ambiguous"], [])

    def test_story_cards_still_has_no_network_or_browser_voice(self):
        src = (ROOT / "site/story-cards.js").read_text(encoding="utf-8")
        for bad in ("fetch(", "XMLHttpRequest", "speechSynthesis", "api."):
            self.assertNotIn(bad, src)


if __name__ == "__main__":
    unittest.main()
