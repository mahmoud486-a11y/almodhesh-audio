"""اختبارات درس الأخبار الشخصي: دون شبكة ودون مفاتيح ودون أي استهلاك."""
import json
import shutil
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hermetic  # noqa: E402,F401
import daily_lesson as dl  # noqa: E402
import news_lesson as nl  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
GOOD = {"max_credit_limit_extension": 0, "can_extend_character_limit": False, "character_limit": 155068, "character_count": 5000}


class GuardTests(unittest.TestCase):
    def test_six_months_from_activation(self):
        self.assertEqual(nl.expiry(), date(2027, 6, 8))
        nl.check_not_expired(date(2027, 6, 7))
        with self.assertRaises(nl.Expired):
            nl.check_not_expired(date(2027, 6, 8))
        self.assertTrue(issubclass(nl.Expired, nl.Stop))

    def test_month_end_clamps(self):
        self.assertEqual(nl.add_months(date(2026, 8, 31), 6), date(2027, 2, 28))

    def test_overage_must_be_confirmed_off(self):
        self.assertEqual(nl.check_subscription(GOOD, 1500), 150068)
        for bad in ({**GOOD, "max_credit_limit_extension": 100000}, {**GOOD, "can_extend_character_limit": True},
                    {k: v for k, v in GOOD.items() if k != "max_credit_limit_extension"}):
            with self.assertRaises(nl.Stop):
                nl.check_subscription(bad, 1500)

    def test_insufficient_balance(self):
        with self.assertRaises(nl.Stop):
            nl.check_subscription({**GOOD, "character_count": 155000}, 1500)


class TodayLessonTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "audio").mkdir()
        self.lesson_path = self.tmp / "2026-12-08.json"
        shutil.copy(ROOT / "tests/fixtures/archive/2026-12-08.json", self.lesson_path)
        d = json.loads(self.lesson_path.read_text(encoding="utf-8"))  # الدرس الحي صار مكتمل الصوت؛ نعيده إلى حالته قبل التوليد
        d["pending_audio"] = True
        for view in (d, d["levels"]["intermediate"]):
            view["audio"] = {"stories": None, "words": None, "stories_ar": None}
        self.lesson_path.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        self.patches = [mock.patch.object(dl, "SITE", self.tmp), mock.patch.object(dl, "AUDIO_MANIFEST", self.tmp / "audio" / "manifest.json"),
                        mock.patch.object(dl, "USAGE_PATH", self.tmp / "usage.json")]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        shutil.rmtree(self.tmp)

    def test_lesson_shape(self):
        d = json.loads(self.lesson_path.read_text(encoding="utf-8"))
        v = d["levels"]["intermediate"]
        self.assertEqual(list(d["levels"]), ["intermediate"])
        self.assertEqual((len(v["stories"]), len(v["words"]), len(v["exercises"])), (5, 20, 3))
        sentence_tokens = {t for s in v["stories"] for t in dl.tokens(s["en"])}
        self.assertTrue(all(w[0] in sentence_tokens for w in v["words"]))
        self.assertFalse(sentence_tokens - set(v["translations"]))
        self.assertTrue(all(s["url"].startswith("https://www.aljazeera.com/") for s in v["stories"]))
        chars = sum(len(s["en"]) for s in v["stories"]) + sum(len(w[0]) for w in v["words"]) + sum(len(s["ar"]) for s in v["stories"])
        self.assertLessEqual(chars, dl.DAILY_MAX_CHARS)

    def test_audio_only_elevenlabs_and_published_when_complete(self):
        calls = []
        def fake(text, key, voice, model, fmt):
            calls.append((voice, model, len(text)))
            return b"ID3"
        with mock.patch.object(nl.tts, "synthesize", fake):
            ok = nl.generate_audio(self.lesson_path, "k", fetch_subscription=lambda: GOOD)
        self.assertTrue(ok)
        self.assertEqual(len(calls), 30)
        self.assertEqual({c[1] for c in calls}, {"eleven_multilingual_v2"})
        self.assertEqual({c[0] for c in calls}, {"21m00Tcm4TlvDq8ikWAM", "fkqevZRU7Xj52dY1CTkq"})
        d = json.loads(self.lesson_path.read_text(encoding="utf-8"))
        self.assertNotIn("pending_audio", d)
        a = d["levels"]["intermediate"]["audio"]
        self.assertEqual((len(a["stories"]), len(a["words"]), len(a["stories_ar"])), (5, 20, 5))
        usage = json.loads((self.tmp / "usage.json").read_text())
        self.assertLessEqual(sum(usage.values()), dl.DAILY_MAX_CHARS)
        with mock.patch.object(nl.tts, "synthesize", side_effect=AssertionError("no regeneration")):
            self.assertTrue(nl.generate_audio(self.lesson_path, "k", fetch_subscription=lambda: GOOD))

    def test_unsafe_subscription_blocks_every_call(self):
        with mock.patch.object(nl.tts, "synthesize", side_effect=AssertionError("must not call")):
            with self.assertRaises(nl.Stop):
                nl.generate_audio(self.lesson_path, "k", fetch_subscription=lambda: {**GOOD, "max_credit_limit_extension": 5})
        self.assertIn("pending_audio", json.loads(self.lesson_path.read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
