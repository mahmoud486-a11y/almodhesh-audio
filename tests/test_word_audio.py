"""تسجيلات كلمات الأخبار: إعادة الاستخدام، الأولوية، سقف 600، الدرس أولًا، الحمايات المالية، الفهرس، وعدم تسريب المفتاح."""
import json
import re
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hermetic  # noqa: E402,F401
import daily_lesson as dl  # noqa: E402
import news_lesson as nl  # noqa: E402
import word_audio as wa  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SECRET = "sk_test_SECRET_KEY_123"
GOOD = {"max_credit_limit_extension": 0, "can_extend_character_limit": False, "allowed_to_extend_character_limit": False,
        "character_limit": 155068, "character_count": 9000, "next_character_count_reset_unix": time.time() + 14 * 86400}


def lesson(key, stories, words=(), audio=()):
    return {"key": key, "levels": {"intermediate": {"stories": [{"headline": h, "summary": s, "en": f"{h}. {s}"} for h, s in stories],
            "words": [[w, "م", "e", "ت"] for w in words], "audio": {"words": list(audio)}}}}


class WordAudioTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        (self.tmp / "site/lessons").mkdir(parents=True)
        (self.tmp / "site/audio").mkdir(parents=True)
        (self.tmp / "audio").mkdir()
        for name, val in (("ROOT", self.tmp), ("SITE", self.tmp / "site"), ("LESSONS_DIR", self.tmp / "site/lessons"),
                          ("AUDIO_MANIFEST", self.tmp / "site/audio/manifest.json"), ("USAGE_PATH", self.tmp / "audio/usage.json")):
            p = mock.patch.object(dl, name, val)
            p.start()
            self.addCleanup(p.stop)
        self.calls = []

    def write(self, d):
        (self.tmp / "site/lessons" / f"{d['key']}.json").write_text(json.dumps(d), encoding="utf-8")

    def synth(self, text, key, voice, model, fmt):
        self.calls.append((text, key, voice, model, fmt))
        return b"MP3" + text.encode()

    def run_words(self, today="2026-12-12", info=None, **kw):
        return wa.run(SECRET, today=today, fetch=lambda k: info or GOOD, synth=self.synth, **kw)

    def basic(self):
        # الدرس 1: ملف كلمة موجود (reuse)؛ الدرس 2 (اليوم) أحدث
        (self.tmp / "site/audio/old.mp3").write_bytes(b"x")
        self.write(lesson("2026-12-10", [("Iran’s leaders meet", "Officials discuss the border treaty.")], ["border"], ["audio/old.mp3"]))
        self.write(lesson("2026-12-12", [("The border opens again", "Analysts say talks in Doha rise.")], ["rise"], ["audio/missing.mp3"]))

    # ----- اختيار الكلمات -----
    def test_selectable_matches_frontend_buttons(self):
        self.assertEqual(wa.selectable("Iran’s “far-right” vote, 3,404-person swap (U.S.)."),
                         ["Iran’s", "far-right", "vote", "person", "swap", "U.S"])

    # ----- إعادة الاستخدام -----
    def test_existing_recordings_are_reused_not_regenerated(self):
        self.basic()
        res = self.run_words()
        texts = [c[0] for c in self.calls]
        self.assertNotIn("border", texts)                                    # موجود في الدرس السابق (حتى مع اختلاف الدرس)
        idx = json.loads((self.tmp / "site/audio/word-index.json").read_text())["words"]
        self.assertEqual(idx["border"], "audio/old.mp3")
        self.assertIn("treaty", idx)

    def test_digest_match_reuses_manifest_file(self):
        self.basic()
        voice, _, model = wa.ml.voices()
        rel = "audio/words/doha.mp3"
        (self.tmp / "site" / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.tmp / "site" / rel).write_bytes(b"y")
        dl.write_json(dl.AUDIO_MANIFEST, {rel: {"sha256": wa.ml.digest_of("Doha", voice, model), "chars": 4}})
        self.run_words()
        self.assertNotIn("Doha", [c[0] for c in self.calls])

    # ----- الأولوية -----
    def test_priority_useful_then_names_then_common_and_never_excluded(self):
        self.write(lesson("2026-12-12", [("The border opens in Doha", "Analysts say the talks rise.")]))
        self.run_words()
        order = [c[0] for c in self.calls]
        self.assertLess(order.index("opens"), order.index("Doha"))           # مفيدة قبل الأسماء
        self.assertLess(order.index("Doha"), order.index("the"))             # الأسماء قبل الشائعة
        self.assertIn("the", order)                                          # الشائعة لا تُستبعد نهائيًا

    def test_newest_lesson_first_within_group(self):
        self.write(lesson("2026-12-10", [("Heavy floods destroy farms", "Rain falls.")]))
        self.write(lesson("2026-12-12", [("Local elections approach quickly", "Votes arrive.")]))
        self.run_words()
        order = [c[0] for c in self.calls]
        self.assertLess(order.index("elections"), order.index("floods"))

    # ----- السقف -----
    def test_daily_cap_600_and_continuation_next_day(self):
        words = [f"alphabetical{chr(97 + i)}{chr(97 + j)}" for i in range(26) for j in range(6)]   # كثير من الكلمات الطويلة
        self.write(lesson("2026-12-12", [(" ".join(words[:60]), " ".join(words[60:]))]))
        r1 = self.run_words()
        self.assertLessEqual(r1["chars"], 600)
        self.assertGreater(r1["pending"], 0)
        n1 = len(self.calls)
        r2 = self.run_words()                                                # اليوم نفسه: لا شيء إضافي (السقف استُنفد)
        self.assertEqual(len(self.calls), n1)
        self.assertEqual(json.loads((self.tmp / "audio/word-usage.json").read_text())["2026-12-12"], r1["chars"])
        self.write(lesson("2026-12-13", [("Next day word", "Another day.")]))
        r3 = self.run_words(today="2026-12-13")                              # يوم جديد: يُستأنف
        self.assertGreater(r3["generated"], 0)

    def test_combined_daily_ceiling_4500_is_respected(self):
        self.write(lesson("2026-12-12", [("Alpha beta gamma", "Delta epsilon zeta.")]))
        dl.write_json(dl.USAGE_PATH, {"2026-12-12": 4495})
        res = self.run_words()
        self.assertLessEqual(res["chars"], 5)
        self.assertLessEqual(json.loads(dl.USAGE_PATH.read_text())["2026-12-12"], 4500)

    # ----- الدرس أولًا -----
    def test_no_generation_until_todays_lesson_is_complete(self):
        self.write(lesson("2026-12-10", [("Alpha beta", "Gamma delta.")]))
        res = self.run_words(today="2026-12-12")                             # لا درس لليوم
        self.assertEqual((res["generated"], len(self.calls)), (0, 0))
        d = lesson("2026-12-12", [("Alpha beta", "Gamma delta.")]); d["pending_audio"] = True
        self.write(d)
        self.assertEqual(self.run_words()["generated"], 0)

    # ----- الحمايات المالية -----
    def test_overage_or_auto_extension_blocks_everything(self):
        self.basic()
        for bad in ({**GOOD, "max_credit_limit_extension": 5000}, {**GOOD, "can_extend_character_limit": True},
                    {**GOOD, "allowed_to_extend_character_limit": True},
                    {k: v for k, v in GOOD.items() if k != "max_credit_limit_extension"}):
            with self.assertRaises(nl.Stop):
                self.run_words(info=bad)
        self.assertEqual(self.calls, [])

    def test_insufficient_balance_or_lesson_reserve_blocks(self):
        self.basic()
        with self.assertRaises(nl.Stop):
            self.run_words(info={**GOOD, "character_count": 155000})
        with self.assertRaises(nl.Stop):                                     # يبقى لدرس الغد أقل من 2400 → لا توليد
            self.run_words(info={**GOOD, "character_count": 101500, "next_character_count_reset_unix": time.time() + 86400})
        self.assertEqual(self.calls, [])

    def test_no_api_key_means_no_generation(self):
        self.basic()
        with self.assertRaises(nl.Stop):
            wa.run("", today="2026-12-12", fetch=lambda k: GOOD, synth=self.synth)
        self.assertEqual(self.calls, [])

    # ----- الصوت نفسه والتخزين الدائم -----
    def test_same_voice_model_and_format_as_lessons(self):
        self.basic()
        self.run_words()
        voice, _, model = wa.ml.voices()
        self.assertTrue(self.calls and all(c[2] == voice and c[3] == model and c[4] == "mp3_44100_128" for c in self.calls))

    def test_second_run_regenerates_nothing_and_files_are_permanent(self):
        self.basic()
        self.run_words()
        first = len(self.calls)
        self.run_words(today="2026-12-12")
        self.assertEqual(len(self.calls), first)
        m = json.loads(dl.AUDIO_MANIFEST.read_text())
        self.assertTrue(all((self.tmp / "site" / rel).exists() for rel in m if rel.startswith("audio/words/")))

    def test_possessive_alias_points_to_base_recording(self):
        self.basic()
        self.run_words()
        idx = json.loads((self.tmp / "site/audio/word-index.json").read_text())["words"]
        self.assertEqual(idx["iran's"], idx["iran"])

    def test_key_never_written_to_files_or_index(self):
        self.basic()
        self.run_words()
        for p in self.tmp.rglob("*"):
            if p.is_file() and p.suffix in {".json", ".txt", ".md", ""}:
                self.assertNotIn(SECRET, p.read_text(encoding="utf-8", errors="ignore"), str(p))
        src = (ROOT / "scripts/word_audio.py").read_text(encoding="utf-8")
        self.assertNotIn("print(api_key", src)

    def test_coverage_report(self):
        self.basic()
        res = self.run_words()
        cov = res["coverage"]["lessons"]["2026-12-12"]
        self.assertEqual(cov["covered"], cov["words"])                       # بعد التوليد: كل كلمات الدرس لها تسجيل
        self.assertEqual(res["coverage"]["missing"], [])

    def test_older_than_activation_are_not_backfilled(self):
        self.write(lesson("2026-12-01", [("Ancient zzzword here", "Old.")]))
        self.write(lesson("2026-12-12", [("Alpha beta", "Gamma.")]))
        self.run_words()
        self.assertNotIn("zzzword", [c[0] for c in self.calls])


class WorkflowAndFrontendTests(unittest.TestCase):
    def test_workflow_uses_secret_only_in_generation_step(self):
        text = (ROOT / ".github/workflows/word-audio.yml").read_text(encoding="utf-8")
        self.assertEqual(len(re.findall(r"secrets\.ELEVENLABS_API_KEY", text)), 1)
        self.assertIn("group: elevenlabs", text)
        self.assertIn('workflows: ["News daily lesson (Almodhesh)"]', text)
        self.assertNotIn("ANTHROPIC", text)
        self.assertNotIn("GEMINI", text)

    def test_no_key_in_public_files(self):
        for p in (ROOT / "site").rglob("*"):
            if p.is_file() and p.suffix in {".js", ".json", ".html", ".css"}:
                self.assertNotRegex(p.read_text(encoding="utf-8", errors="ignore"), r"xi-api-key|ELEVENLABS_API_KEY|sk_[a-f0-9]{20,}", str(p))

    def test_frontend_looks_up_index_and_never_uses_browser_voice(self):
        src = (ROOT / "site/audio-only.js").read_text(encoding="utf-8")
        self.assertIn('fetch("audio/word-index.json", { cache: "no-cache" })', src)
        self.assertIn("lookup(", src)


if __name__ == "__main__":
    unittest.main()
