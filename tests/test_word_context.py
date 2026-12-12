"""معاني وأمثلة الكلمات السياقية: مفتاح (درس، خبر، كلمة)، حد طلبين يوميًا، إيقاف 429 فوريًا، الدرس أولًا، التحقق، والأمان."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hermetic  # noqa: E402,F401
import daily_lesson as dl  # noqa: E402
import news_lesson as nl  # noqa: E402
import word_context as wc  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SECRET = "AIza_TEST_SECRET_123"


def lesson(key, stories):
    return {"key": key, "levels": {"intermediate": {"stories": [{"headline": h, "summary": s, "en": f"{h}. {s}"} for h, s in stories],
            "words": [], "audio": {"words": []}}}}


def good(n, word):
    return {"n": n, "m": "معنى", "e": f"People often talk about the {word} at home.", "a": "يتحدث الناس كثيرًا عن ذلك في البيت."}


class ContextTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        (self.tmp / "site/lessons").mkdir(parents=True)
        (self.tmp / "audio").mkdir()
        for name, val in (("ROOT", self.tmp), ("SITE", self.tmp / "site"), ("LESSONS_DIR", self.tmp / "site/lessons")):
            p = mock.patch.object(dl, name, val)
            p.start()
            self.addCleanup(p.stop)
        self.prompts, self.models = [], []
        self.write(lesson("2026-12-11", [("Bank rate holds", "The bank may bank on growth.")]))
        self.write(lesson("2026-12-12", [("River bank floods", "Crews reach the bank at dawn."), ("Court rules", "Judges rule on the case.")]))

    def write(self, d):
        (self.tmp / "site/lessons" / f"{d['key']}.json").write_text(json.dumps(d), encoding="utf-8")

    def fake(self, mode="good"):
        def g(prompt, key, model):
            self.prompts.append(prompt); self.models.append(model)
            rows = re.findall(r"^(\d+) \| \S+ \| (.+)$", prompt, re.M)
            if mode == "429":
                raise wc.QuotaStop("429")
            if mode == "503":
                raise nl.Stop("503")
            return {"items": [good(int(n), w) for n, w in rows]}
        return g

    def run_ctx(self, today="2026-12-12", mode="good", **kw):
        return wc.run(SECRET, today=today, gemini=self.fake(mode), **kw)

    def store(self):
        return json.loads((self.tmp / "site/word-context.json").read_text())

    # ---- المفتاح: درس + خبر + كلمة ----
    def test_same_word_in_two_stories_has_separate_entries(self):
        self.run_ctx()
        s = self.store()["lessons"]
        self.assertIn("bank", s["2026-12-12"]["0"])
        self.assertNotIn("bank", s["2026-12-12"].get("1", {}))     # الخبر الثاني لا يحتوي bank
        self.assertIn("bank", s["2026-12-11"]["0"])                # درس آخر: مدخل مستقل
        self.assertEqual({"m", "e", "a"}, set(s["2026-12-12"]["0"]["bank"]))

    def test_items_cover_every_selectable_word_per_story(self):
        items = wc.items_for(wc.wa.personal_lessons())
        keys = {(i["date"], i["story"], i["key"]) for i in items}
        self.assertIn(("2026-12-12", 1, "judges"), keys)
        self.assertIn(("2026-12-12", 0, "river"), keys)
        self.assertEqual(len(items), len(keys))

    # ---- حد الطلبات ----
    def test_at_most_two_requests_per_day_across_runs(self):
        self.run_ctx(); self.run_ctx(); self.run_ctx()
        self.assertLessEqual(len(self.prompts), 2)
        self.assertEqual(json.loads((self.tmp / "audio/word-context-usage.json").read_text())["2026-12-12"], len(self.prompts))

    def test_batch_and_two_requests_cover_backlog_over_days(self):
        with mock.patch.object(wc, "BATCH", 5):
            self.run_ctx()
            self.assertEqual(len(self.prompts), 2)
            r2 = self.run_ctx(today="2026-12-13") if (self.tmp / "site/lessons/2026-12-13.json").exists() else None
            self.assertIsNone(r2)
            self.write(lesson("2026-12-13", [("Quiet day", "Nothing here.")]))
            r3 = self.run_ctx(today="2026-12-13")
            self.assertEqual(r3["requests"], 2)

    def test_429_stops_immediately_without_retry_or_other_model(self):
        r = self.run_ctx(mode="429")
        self.assertEqual(len(self.prompts), 1)
        self.assertEqual(r["requests"], 1)
        self.assertIn("429", r["stopped"])
        self.assertFalse((self.tmp / "site/word-context.json").exists())

    def test_429_http_error_maps_to_quota_stop_with_single_request(self):
        calls = []
        def opener(req, timeout=0):
            calls.append(req.full_url)
            raise urllib.error.HTTPError(req.full_url, 429, "Too Many", {}, None)
        with self.assertRaises(wc.QuotaStop):
            wc.call_once("p", SECRET, "m1", opener=opener)
        self.assertEqual(len(calls), 1)

    def test_5xx_counts_as_request_and_next_uses_other_model(self):
        r = self.run_ctx(mode="503")
        self.assertEqual(r["requests"], 2)
        self.assertEqual(len(set(self.models)), 2)

    # ---- الدرس أولًا ----
    def test_no_requests_before_todays_lesson_exists_or_when_pending(self):
        r = self.run_ctx(today="2026-12-14")
        self.assertEqual(self.prompts, [])
        self.assertIn("الدرس أولًا", r["skipped"])
        d = lesson("2026-12-14", [("A story", "Text here.")]); d["pending_audio"] = True
        self.write(d)
        self.run_ctx(today="2026-12-14")
        self.assertEqual(self.prompts, [])

    def test_dry_run_makes_no_requests_or_writes(self):
        self.run_ctx(dry_run=True)
        self.assertEqual(self.prompts, [])
        self.assertFalse((self.tmp / "audio/word-context-usage.json").exists())

    # ---- التحقق ----
    def test_invalid_items_are_not_saved(self):
        def g(prompt, key, model):
            rows = re.findall(r"^(\d+) \| \S+ \| (.+)$", prompt, re.M)
            out = []
            for n, w in rows:
                n = int(n)
                if n == 1:
                    out.append({"n": n, "m": "معنى", "e": "Too short.", "a": "قصير"})                   # أقل من 6 كلمات
                elif n == 2:
                    out.append({"n": n, "m": "meaning", "e": f"People often talk about the {w} at home.", "a": "ترجمة"})   # معنى بلا عربية
                elif n == 3:
                    out.append({"n": n, "m": "معنى", "e": "People often talk about something else entirely here.", "a": "ترجمة"})  # لا تحوي الكلمة
                else:
                    out.append(good(n, w))
            return {"items": out}
        wc.run(SECRET, today="2026-12-12", gemini=g)
        s = self.store()["lessons"]
        total = sum(len(v) for d in s.values() for v in d.values())
        self.assertEqual(total, len(wc.items_for(wc.wa.personal_lessons())) - 3)

    def test_example_must_not_copy_source_sentence(self):
        text = "Crews reach the bank at dawn today"
        self.assertTrue(wc.item_errors({"m": "ضفة", "e": "Crews reach the bank at dawn", "a": "ترجمة"}, "bank", text))
        self.assertFalse(wc.item_errors({"m": "ضفة", "e": "We sat on the river bank and talked.", "a": "جلسنا على ضفة النهر."}, "bank", text))

    def test_possessive_and_inflection_accepted(self):
        self.assertTrue(wc.contains_word("The party's leaders met on Monday morning.", "party's"))
        self.assertTrue(wc.contains_word("She was voting early in the morning today.", "vote"))
        self.assertFalse(wc.contains_word("She was singing early in the morning today.", "vote"))

    # ---- الأولوية والاستكمال ----
    def test_useful_before_names_before_common_and_newest_first(self):
        self.write(lesson("2026-12-12", [("Analysts praise Doha talks", "The talks about the border continue.")]))
        todo = wc.pending(wc.wa.personal_lessons(), {"version": 1, "lessons": {}})
        groups = [i["group"] for i in todo]
        self.assertEqual(groups, sorted(groups))
        first_useful = [i for i in todo if i["group"] == 0][0]
        self.assertEqual(first_useful["date"], "2026-12-12")
        self.assertIn(2, groups)                                    # الشائعة ليست مستبعدة

    def test_saved_entries_are_not_requested_again(self):
        self.run_ctx()
        self.prompts.clear()
        self.run_ctx(today="2026-12-12")
        self.assertEqual(self.prompts, [])

    # ---- الأمان ----
    def test_secret_never_written_and_no_audio_generated(self):
        self.run_ctx()
        for p in self.tmp.rglob("*"):
            if p.is_file():
                self.assertNotIn(SECRET.encode(), p.read_bytes())
        self.assertFalse(list(self.tmp.rglob("*.mp3")))

    def test_prompt_forbids_invented_facts_and_sets_length(self):
        self.run_ctx()
        p = self.prompts[0]
        self.assertIn("never invent facts", p)
        self.assertIn("6-14 words", p)
        self.assertIn("AS USED IN THAT STORY", p)

    def test_workflow_uses_gemini_secret_in_one_step_and_no_paid_keys(self):
        y = (ROOT / ".github/workflows/word-context.yml").read_text(encoding="utf-8")
        self.assertEqual(y.count("secrets.GEMINI_API_KEY"), 1)
        for bad in ("ELEVENLABS", "ANTHROPIC", "sk-ant"):
            self.assertNotIn(bad, y)
        self.assertIn("workflow_run", y)
        self.assertIn("conclusion == 'success'", y)

    def test_no_keys_in_public_files(self):
        pat = re.compile(r"AIza[0-9A-Za-z_-]{20,}|sk_[0-9a-f]{20,}")
        for p in list((ROOT / "site").rglob("*.js")) + list((ROOT / "site").rglob("*.json")):
            self.assertIsNone(pat.search(p.read_text(encoding="utf-8", errors="ignore")), p)


NODE = r"""
const {contextFor, withContext} = require(process.argv[1]);
const store = {lessons: {'2026-12-12': {'0': {bank: {m: 'ضفة', e: 'We sat on the river bank.', a: 'جلسنا.'}, "party's": {m: 'حزب', e: 'x', a: 'y'}},
                                       '1': {bank: {m: 'مصرف', e: 'The bank opens at nine today.', a: 'يفتح.'}}}}};
console.log(JSON.stringify([contextFor(store,'2026-12-12',0,'Bank').m, contextFor(store,'2026-12-12',1,'bank').m, contextFor(store,'2026-12-12',2,'bank'),
  contextFor(store,'2026-12-11',0,'bank'), contextFor(store,'2026-12-12',0,"Party’s").m, contextFor(null,'x',0,'a'), contextFor(store,'2026-12-12',0,'constructor'),
  withContext(store,'2026-12-12',1,['Bank','بنك']), withContext(store,'2026-12-12',2,['Bank','بنك']), withContext(null,'d',0,['Bank','بنك'])]));
"""


@unittest.skipUnless(shutil.which("node"), "node غير متوفر")
class FrontendLookupTests(unittest.TestCase):
    def test_lookup_is_per_lesson_story_word(self):
        out = subprocess.run(["node", "-e", NODE, str(ROOT / "site/story-cards.js")], capture_output=True, text=True, check=True)
        r = json.loads(out.stdout)
        self.assertEqual(r[0:2], ["ضفة", "مصرف"])                 # الكلمة نفسها: معنيان مختلفان بحسب الخبر
        self.assertIsNone(r[2]); self.assertIsNone(r[3])           # خبر/درس آخر: لا مدخل
        self.assertEqual(r[4], "حزب")                              # ’ و 's
        self.assertIsNone(r[5]); self.assertIsNone(r[6])
        self.assertEqual(r[7], ["Bank", "مصرف", "The bank opens at nine today.", "يفتح."])
        self.assertEqual(r[8], ["Bank", "بنك"])                    # بلا سياق: كما حُفظت
        self.assertEqual(r[9], ["Bank", "بنك"])

    def test_loader_fetches_only_the_static_context_file(self):
        src = (ROOT / "site/word-context.js").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r'fetch\("([^"]+)"', src), ["word-context.json"])
        for bad in ("speechSynthesis", "api.", "key", "http"):
            self.assertNotIn(bad, src)

    def test_page_and_service_worker_register_loader_before_cards(self):
        html = (ROOT / "site/index.html").read_text(encoding="utf-8")
        self.assertLess(html.index("word-context.js"), html.index("story-cards.js"))
        self.assertIn("word-context.js", (ROOT / "site/sw.js").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
