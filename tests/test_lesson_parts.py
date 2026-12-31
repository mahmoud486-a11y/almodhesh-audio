"""الخط المقسَّم: استئناف الأجزاء، مزوّد Groq الاختياري، حدود مالية، ولا مفاتيح في السجلات."""
import copy
import io
import json
import shutil
import sys
import tempfile
import unittest
import urllib.error
from datetime import datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import daily_lesson as dl  # noqa: E402
import lesson_parts as lp  # noqa: E402
import news_daily as nd  # noqa: E402
import news_lesson as nlz  # noqa: E402
import test_news_daily as tnd  # noqa: E402

SECRET = "gsk_TESTSECRET_do_not_leak_1234567890"


class PartsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        for name, val in (("LESSONS_DIR", self.tmp / "lessons"), ("SITE", self.tmp / "site"), ("AUDIO_MANIFEST", self.tmp / "m.json"),
                          ("USAGE_PATH", self.tmp / "u.json"), ("ROOT", self.tmp)):
            p = mock.patch.object(dl, name, val)
            p.start()
            self.addCleanup(p.stop)
        for n in ("lessons", "site", "audio"):
            (self.tmp / n).mkdir()
        for name, val in (("drafts_dir", lambda: self.tmp / "drafts"), ("groq_usage_path", lambda: self.tmp / "groq.json")):
            p = mock.patch.object(lp, name, val)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(nd, "story_count", lambda: 6)
        p.start()
        self.addCleanup(p.stop)
        self.cands = nd.candidates(tnd.fake_rss())
        self.full = tnd.good_answer(self.cands)

    def run_daily(self, gem, groq=None, key=None, **kw):
        return nd.run("k", rss=kw.pop("rss", tnd.fake_rss), gemini=tnd.parts(gem), groq=groq, groq_key=key,
                      now=datetime(2026, 12, 9, 10), subscription=lambda: tnd.GOOD_SUB, eleven_key="e", **kw)

    def draft(self):
        return json.loads((self.tmp / "drafts/2026-12-09.json").read_text(encoding="utf-8"))

    def test_resume_requests_only_missing_components_and_skips_rss(self):
        n = {"c": 0}
        def flaky(t, k, **kw):
            n["c"] += 1
            if "[[PART:story:4]]" in t or "[[PART:exercises]]" in t:
                raise nlz.Stop("503")
            return self.full
        with self.assertRaises(nlz.Stop):
            self.run_daily(flaky)
        d = self.draft()
        self.assertTrue({"1", "2", "3"} <= set(d["stories"]))
        self.assertNotIn("4", d["stories"])
        asked = []
        def fine(t, k, **kw):
            asked.append(PART := tnd.PART.search(t).group(0) if tnd.PART.search(t) else "review")
            return self.full
        def no_rss():
            raise AssertionError("RSS must come from the draft snapshot")
        self.run_daily(fine, rss=no_rss)
        for done in ("[[PART:select]]", "[[PART:story:1]]", "[[PART:story:2]]", "[[PART:story:3]]"):
            self.assertNotIn(done, asked)
        self.assertIn("[[PART:story:4]]", asked)
        self.assertIn("[[PART:exercises]]", asked)
        self.assertEqual(len(list((self.tmp / "lessons").glob("*.json"))), 1)

    def test_two_story_lesson_end_to_end_with_real_config(self):
        self.assertEqual(nlz.settings()["stories"], 2)
        with mock.patch.object(nd, "story_count", nd.story_count.__wrapped__ if hasattr(nd.story_count, "__wrapped__") else (lambda: int(nlz.settings()["stories"]))):
            full = copy.deepcopy(self.full)
            full["stories"] = full["stories"][:2]
            seeded = tnd.good_answer(self.cands[:0] or self.cands)
            per = []
            for st in full["stories"]:
                text = nd.spoken(st["headline"], st["summary"])
                per.append([t for t in dict.fromkeys(nd.dl.tokens(text)) if nd.occurs(t, text)])
            words, seen = [], set()
            for k in range(30):
                for own in per:
                    if k < len(own) and own[k] not in seen and len(words) < 20:
                        seen.add(own[k])
                        words.append({"en": own[k], "ar": "معنى", "example_en": f"I like {own[k]} every day.", "example_ar": "أحب ذلك كل يوم."})
            full["words"] = words
            asked = []
            def gem(t, k, **kw):
                m = tnd.PART.search(t)
                asked.append(m.group(0) if m else "review")
                return full
            path = self.run_daily(gem)
            lesson = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(len(lesson["levels"]["intermediate"]["stories"]), 2)
            self.assertEqual(len(lesson["levels"]["intermediate"]["words"]), 20)
            self.assertNotIn("[[PART:story:3]]", asked)
            self.assertIn("[[PART:story:2]]", asked)
            sel = lp.select_prompt(self.cands, "x", 2)
            self.assertIn("two most significant global news events", sel)
            self.assertIn("never claim a story was shown on any TV programme", sel)
            self.assertIn("no category or region quotas", sel)

    def test_groq_completes_when_gemini_is_down(self):
        seen = []
        def groq(text, key, **kw):
            seen.append(key)
            if not tnd.PART.search(text):          # مراجعة الجودة: لا تصحيحات
                return {"stories": [], "words_ar": {}}
            return tnd.component(self.full, text)
        def dead(t, k, **kw):
            raise nlz.Stop("503")
        path = self.run_daily(dead, groq=groq, key=SECRET)
        self.assertTrue(path.exists())
        self.assertTrue(seen)
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["review"]["model"], "groq:" + lp.GROQ_MODELS[0])  # المراجعة أيضًا تنجو من تعطل Gemini

    def test_groq_never_called_without_key(self):
        def groq(*a, **k):
            raise AssertionError("no key: Groq must not be called")
        with self.assertRaises(nlz.Stop):
            self.run_daily(lambda t, k, **kw: (_ for _ in ()).throw(nlz.Stop("503")), groq=groq, key=None)

    def test_groq_failure_falls_to_gemini_and_never_retries(self):
        calls = {"g": 0}
        def groq(*a, **k):
            calls["g"] += 1
            raise nlz.Stop("429")
        path = self.run_daily(lambda t, k, **kw: self.full, groq=groq, key=SECRET)
        self.assertTrue(path.exists())
        self.assertLessEqual(calls["g"], 0)   # Gemini يعمل: Groq لا يُلمس أصلًا

    def test_invalid_groq_output_is_rejected_by_production_rules(self):
        def groq(text, key, **kw):
            out = copy.deepcopy(tnd.component(self.full, text))
            if "[[PART:story:1]]" in text:
                out["summary"] = "Vladimir Putin invented this. It is not in the feed."
            return out
        def gem(t, k, **kw):
            if "[[PART:story:1]]" in t:
                raise nlz.Stop("503")
            return self.full
        with self.assertRaises(nlz.Stop):
            self.run_daily(gem, groq=groq, key=SECRET)
        self.assertNotIn("1", self.draft().get("stories", {}))
        self.assertEqual(list((self.tmp / "lessons").glob("*.json")), [])

    def test_final_validation_still_blocks_invented_facts_and_invalidates_only_accused(self):
        bad = copy.deepcopy(self.full)
        bad["stories"][1]["summary"] = "Vladimir Putin met leaders. It aims to address concerns."
        # الجزء يُرفض عند الفحص الجزئي، فلا يُحفظ ولا يُنشر
        with self.assertRaises(nlz.Stop):
            self.run_daily(lambda t, k, **kw: bad)
        self.assertNotIn("2", self.draft()["stories"])
        self.assertIn("1", self.draft()["stories"])
        self.assertEqual(list((self.tmp / "lessons").glob("*.json")), [])

    def test_groq_call_has_no_paid_params_counts_and_never_leaks_key(self):
        seen = {}
        def opener(req, timeout):
            seen["url"], seen["hdr"], seen["body"] = req.full_url, dict(req.header_items()), json.loads(req.data)
            return io.BytesIO(json.dumps({"choices": [{"message": {"content": json.dumps({"ok": 1})}}]}).encode())
        out = lp.call_groq("hi", SECRET, opener, models=["m"], day="2026-12-09", sleep=lambda s: None, pace=0)
        self.assertEqual(out, {"ok": 1})
        self.assertTrue(seen["url"].startswith("https://api.groq.com/"))
        self.assertEqual(lp.groq_calls_today("2026-12-09"), 1)
        for bad in ("service_tier", "stream", "tools"):
            self.assertNotIn(bad, seen["body"])
        self.assertNotIn(SECRET, (self.tmp / "groq.json").read_text(encoding="utf-8"))

    def test_groq_429_stops_without_retry_and_error_has_no_key(self):
        n = {"c": 0}
        def opener(req, timeout):
            n["c"] += 1
            raise urllib.error.HTTPError(req.full_url, 429, "limit " + "x", {}, None)
        with self.assertRaises(nlz.Stop) as cm:
            lp.call_groq("hi", SECRET, opener, models=["m"], day="2026-12-09", sleep=lambda s: None, pace=0)
        self.assertEqual(n["c"], 1)
        self.assertNotIn(SECRET, str(cm.exception))

    def test_groq_minute_limit_waits_once_then_succeeds_but_daily_limit_stops(self):
        calls, waits = [], []
        def opener(req, timeout):
            calls.append(1)
            if len(calls) == 1:
                raise urllib.error.HTTPError(req.full_url, 429, "tpm", {"retry-after": "12"}, None)
            return io.BytesIO(json.dumps({"choices": [{"message": {"content": json.dumps({"ok": 1})}}]}).encode())
        self.assertEqual(lp.call_groq("hi", SECRET, opener, models=["m"], day="2026-12-09", sleep=waits.append, pace=0), {"ok": 1})
        self.assertEqual((len(calls), 13 in waits), (2, True))
        calls.clear()
        def daily(req, timeout):
            calls.append(1)
            raise urllib.error.HTTPError(req.full_url, 429, "rpd", {"retry-after": "6000"}, None)
        with self.assertRaises(nlz.Stop):
            lp.call_groq("hi", SECRET, daily, models=["m"], day="2026-12-09", sleep=lambda s: None, pace=0)
        self.assertEqual(len(calls), 1)            # حد اليوم: لا انتظار ولا إعادة
        calls.clear()
        def always(req, timeout):
            calls.append(1)
            raise urllib.error.HTTPError(req.full_url, 429, "tpm", {"retry-after": "5"}, None)
        with self.assertRaises(nlz.Stop):
            lp.call_groq("hi", SECRET, always, models=["m"], day="2026-12-09", sleep=lambda s: None, pace=0)
        self.assertEqual(len(calls), 2)            # إعادة واحدة فقط

    def test_groq_gpt_oss_uses_low_reasoning_and_part_token_cap(self):
        seen = {}
        def opener(req, timeout):
            seen.update(json.loads(req.data))
            return io.BytesIO(json.dumps({"choices": [{"message": {"content": "<think>x</think>{\"ok\": 1}"}}]}).encode())
        self.assertEqual(lp.call_groq("[[PART:story:1]] x", SECRET, opener, models=["openai/gpt-oss-120b"], day="2026-12-09", sleep=lambda s: None, pace=0), {"ok": 1})
        self.assertEqual((seen["reasoning_effort"], seen["max_completion_tokens"]), ("low", lp.GROQ_MAX_TOKENS["story"]))

    def test_groq_daily_self_cap(self):
        lp.save_json_path = None
        (self.tmp / "groq.json").write_text(json.dumps({"2026-12-09": lp.GROQ_DAILY_MAX}), encoding="utf-8")
        def opener(req, timeout):
            raise AssertionError("cap reached: no request")
        with self.assertRaises(nlz.Stop):
            lp.call_groq("hi", SECRET, opener, models=["m"], day="2026-12-09", sleep=lambda s: None, pace=0)

    def test_repo_has_no_key_and_draft_has_no_key(self):
        self.run_daily(lambda t, k, **kw: self.full, groq=lambda *a, **k: self.full, key=SECRET)
        blob = (self.tmp / "drafts/2026-12-09.json").read_text(encoding="utf-8")
        self.assertNotIn(SECRET, blob)
        for f in (ROOT / "scripts").glob("*.py"):
            self.assertNotIn("gsk_", f.read_text(encoding="utf-8").replace("gsk_TEST", ""), f.name)

    def test_old_drafts_are_pruned(self):
        d = self.tmp / "drafts"
        d.mkdir()
        for day in ("2026-12-01", "2026-12-08", "2026-12-09"):
            (d / f"{day}.json").write_text("{}")
        lp.prune_drafts("2026-12-09")
        self.assertEqual(sorted(p.stem for p in d.glob("*.json")), ["2026-12-08", "2026-12-09"])


if __name__ == "__main__":
    unittest.main()
