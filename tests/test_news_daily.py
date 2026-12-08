"""اختبارات خط الدرس اليومي (Gemini وRSS مزيّفان): دون شبكة ودون مفاتيح."""
import copy
import io
import json
import shutil
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hermetic  # noqa: E402,F401
import daily_lesson as dl  # noqa: E402
import news_daily as nd  # noqa: E402
import news_lesson as nlz  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
TODAY = json.loads((ROOT / "site" / "lessons" / "2026-12-08.json").read_text(encoding="utf-8"))["levels"]["intermediate"]

SRC = [
    ("Far-Right AfD's Ulrich Siegmund elected premier in Germany's Saxony-Anhalt", "Ulrich Siegmund, the AfD's 36-year-old candidate, got 41 votes, only one short of a majority, falling one vote short in the first round.", "News", "/news/2026/12/8/a"),
    ("US shutdown threat: Can Trump pull troops globally?", "Trump says a US government shutdown would force troop withdrawals from Asia, Europe and Africa, but analysts question whether he can.", "News", "/news/2026/12/8/b"),
    ("UN Security Council plans record 11th poll to agree on new UN chief", "The UN Security Council plans a record eleventh round of voting to pick a new UN chief as Antonio Guterres leaves office at the end of the year.", "News", "/news/2026/12/8/c"),
    ("How Israel's ultra-Orthodox parties hold spotlight", "Israel's ultra-Orthodox United Torah Judaism party is in talks with Gadi Eisenkot about joining his new government.", "Show Types", "/video/newsfeed/2026/12/8/d"),
    ("Bangladesh and India face a Ganges dilemma", "The 30-year water treaty between Bangladesh and India over the Ganges expires this week, and the two neighbours have not discussed its future.", "News", "/news/2026/12/8/e"),
    ("Filler one", "Something happened somewhere today.", "News", "/news/f1"), ("Filler two", "Something else happened today.", "News", "/news/f2"),
    ("Filler three", "A third thing happened today.", "News", "/news/f3"), ("Opinion", "Someone thinks something.", "Opinions", "/opinions/x"),
]


def rss_xml():
    items = "".join(f"<item><title>{t}</title><description>{d}</description><link>https://www.aljazeera.com{u}?traffic_source=rss</link><pubDate>x</pubDate><category>{c}</category></item>"
                    for t, d, c, u in SRC)
    return f"<rss><channel>{items}</channel></rss>".encode()


def fake_rss():
    return nd.fetch_rss(lambda req, timeout: io.BytesIO(rss_xml()))


def good_answer(cands):
    ids = {c["url"].rsplit("/", 1)[-1]: c["id"] for c in cands}
    order = ["a", "b", "c", "d", "e"]
    return {"stories": [{"news_id": ids[k], "topic_ar": s["topic"], "en": s["en"], "ar": s["ar"]} for k, s in zip(order, TODAY["stories"])],
            "words": [{"en": w[0], "ar": w[1]} for w in TODAY["words"]], "glossary": TODAY["translations"], "exercises": TODAY["exercises"]}


class DailyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.patches = [mock.patch.object(dl, "LESSONS_DIR", self.tmp)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        shutil.rmtree(self.tmp)

    def test_rss_parse_and_filter(self):
        c = nd.candidates(fake_rss())
        self.assertEqual(len(c), 8)  # الرأي مستبعد
        self.assertTrue(next(x for x in c if x["url"].endswith("/d"))["video"])
        self.assertNotIn("?", c[0]["url"])

    def test_missing_key_stops_without_calls(self):
        with self.assertRaises(nlz.Stop):
            nd.run("", rss=lambda: self.fail("no fetch"), gemini=lambda *a, **k: self.fail("no call"))

    def test_expired_stops(self):
        with mock.patch.object(nlz, "check_not_expired", side_effect=nlz.Stop("x")):
            with self.assertRaises(nlz.Stop):
                nd.run("k", rss=lambda: self.fail("no fetch"))

    def test_valid_answer_writes_pending_lesson_with_links(self):
        cands = nd.candidates(fake_rss())
        path = nd.run("k", rss=fake_rss, gemini=lambda t, k, **kw: good_answer(cands), now=datetime(2026, 12, 9, 6))
        d = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(d["key"], "2026-12-09")
        self.assertTrue(d["pending_audio"])
        st = d["levels"]["intermediate"]["stories"]
        self.assertTrue(all(s["url"].startswith("https://www.aljazeera.com/") and "?" not in s["url"] for s in st))
        self.assertEqual([bool(s.get("video_url")) for s in st], [False, False, False, True, False])

    def test_invented_facts_are_rejected(self):
        cands = nd.candidates(fake_rss())
        bad = copy.deepcopy(good_answer(cands))
        bad["stories"][1]["en"] = "President Donald Trump says a US government shutdown would force 50000 troop withdrawals from Poland, but analysts question whether he can."
        errs = nd.validate(bad, cands)
        self.assertTrue(any("Poland" in e for e in errs) and any("50000" in e for e in errs), errs)
        calls = []
        def gem(t, k, **kw):
            calls.append(t)
            return bad
        with self.assertRaises(nlz.Stop):
            nd.run("k", rss=fake_rss, gemini=gem, now=datetime(2026, 12, 9, 6))
        self.assertEqual(len(calls), 4)  # النموذج الأول مرتين ثم بديلان مجانيان، ثم توقف
        self.assertEqual(list(self.tmp.glob("*.json")), [])

    def test_duplicate_story_sources_rejected(self):
        cands = nd.candidates(fake_rss())
        bad = copy.deepcopy(good_answer(cands))
        bad["stories"][1]["news_id"] = bad["stories"][0]["news_id"]
        self.assertTrue(any("different" in e for e in nd.validate(bad, cands)))

    def test_possessive_names_are_not_false_positives(self):
        cands = nd.candidates(fake_rss())
        ok = copy.deepcopy(good_answer(cands))
        ok["stories"][3]["en"] = "Israel's ultra-Orthodox United Torah Judaism party is in talks with Gadi Eisenkot's team about joining his new government."
        self.assertFalse([e for e in nd.validate(ok, cands) if "Eisenkot" in e or "Israel" in e])

    def test_falls_back_to_next_free_model_on_unavailable(self):
        cands = nd.candidates(fake_rss())
        used = []
        def gem(t, k, models=None):
            used.append(models[0])
            if models[0] == nd.MODELS[0]:
                raise nlz.Stop("404")
            return good_answer(cands)
        nd.run("k", rss=fake_rss, gemini=gem, now=datetime(2026, 12, 9, 6))
        self.assertEqual(used, [nd.MODELS[0], nd.MODELS[0], nd.MODELS[1]])

    def test_gemini_free_only_falls_back_between_free_models(self):
        import urllib.error
        seen = []
        def opener(req, timeout):
            seen.append(req.full_url)
            raise urllib.error.HTTPError(req.full_url, 429, "quota", {}, None)
        with self.assertRaises(nlz.Stop):
            nd.call_gemini("x", "k", opener)
        self.assertTrue(all("generativelanguage.googleapis.com" in u for u in seen))
        self.assertEqual(len(seen), len(nd.MODELS))


if __name__ == "__main__":
    unittest.main()
