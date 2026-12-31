"""النقر على أي كلمة إنجليزية: تسجيل ElevenLabs فوريًا بنقرة واحدة، لا صوت متصفح، والمعنى السياقي من قاموس الدرس أولًا."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import build_site_data as bsd  # noqa: E402


class TapPronunciationTests(unittest.TestCase):
    def setUp(self):
        self.audio = (ROOT / "site/audio-only.js").read_text(encoding="utf-8")
        self.app = (ROOT / "site/app.js").read_text(encoding="utf-8")

    def test_tap_plays_recording_immediately_and_never_a_browser_voice(self):
        self.assertIn("chooseWord = function (word)", self.audio)
        block = self.audio.split("chooseWord = function (word)")[1].split("speechSynthesis.speak = function")[0]
        self.assertIn("lookup(word)", block)
        self.assertIn("audio.play()", block)
        self.assertNotIn("SpeechSynthesisUtterance", block)
        self.assertNotIn("utter(", block)
        self.assertIn("notice()", block)                      # لا تسجيل: رسالة قصيرة فقط

    def test_tap_wrapper_keeps_add_to_flashcards_panel_and_runs_before_context_wrapper(self):
        self.assertIn("appChoose(word);", self.audio)
        html = (ROOT / "site/index.html").read_text(encoding="utf-8")
        self.assertLess(html.index("audio-only.js"), html.index("story-cards.js"))
        self.assertIn("addWordToCards", self.app)

    def test_lesson_glossary_is_embedded_and_preferred_over_general_dictionary(self):
        self.assertIn("lessons[activeKey]?.translations?.[", self.app)
        self.assertLess(self.app.index("lessons[activeKey]?.translations"), self.app.index("automaticTranslations[word.toLowerCase()]"))
        lesson = {"key": "2027-01-01", "date": "x", "archive_date": "x", "archive_title": "t",
                  "levels": {"intermediate": {"stories": [{"en": "a"}], "words": [["a", "ب"]], "translations": {"Premier": "رئيس حكومة الولاية"}}}}
        js = bsd.render([lesson], {"premier": "رئيس وزراء"})
        self.assertIn('"translations":{"premier":"رئيس حكومة الولاية"}', js)

    def test_no_api_key_in_browser_files(self):
        for p in (ROOT / "site").glob("*.js"):
            t = p.read_text(encoding="utf-8")
            for bad in ("xi-api-key", "GROQ_API_KEY", "GEMINI_API_KEY", "ELEVENLABS_API_KEY", "gsk_"):
                self.assertNotIn(bad, t, p.name)


if __name__ == "__main__":
    unittest.main()
