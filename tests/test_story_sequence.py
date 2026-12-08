"""تسلسل الاستماع الآلي: لكل خبر 6 خطوات (إنجليزي 0.70، عربي 1، إنجليزي 0.70، عربي 1، إنجليزي 1، عربي 1) ثم الخبر التالي: 30 خطوة. لا توليد صوت جديد."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent / "site"

JS = r"""
const fs = require('fs'), vm = require('vm');
const code = fs.readFileSync(process.argv[1], 'utf8');
const log = []; let handlers = {};
class Audio { constructor() { this.pause = () => {}; this.playbackRate = 1; this.defaultPlaybackRate = 1; this.preservesPitch = false;
  this._src = ''; }
  set src(v) { this._src = v; this.playbackRate = this.defaultPlaybackRate; log.push({url: v, rate: null, pitch: null}); this._last = log[log.length - 1]; }
  get src() { return this._src; }
  addEventListener(e, f) { handlers[e] = f; }
  play() { this._last.rate = this.playbackRate; this._last.pitch = this.preservesPitch; return Promise.resolve(); } }
const btn = {classList: {add() {}, remove() {}}, after() {}};
const all20 = {after(b) { }};
const doc = {getElementById: id => id === 'playAll20' ? all20 : null, createElement: () => btn, body: {append() {}}};
const ctx = {document: doc, Audio, navigator: {mediaSession: {setActionHandler() {}}}, MediaMetadata: function (o) { this.o = o; },
  activeKey: 'k', activeStories: [1,2,3,4,5].map(i => ({topic: 't' + i})), lessonAudio: {k: [1,2,3,4,5].map(i => 'en' + i)},
  lessonArabicAudio: {k: [1,2,3,4,5].map(i => 'ar' + i)}, stopPlayback() {}, activeHumanAudio: null, setTimeout, clearTimeout};
ctx.window = ctx; vm.createContext(ctx); vm.runInContext(code, ctx);
btn.onclick();
for (let i = 0; i < 60 && handlers.ended; i++) { handlers.ended(); }
console.log(JSON.stringify(log));
"""


@unittest.skipUnless(shutil.which("node"), "node غير متوفر")
class SequenceTests(unittest.TestCase):
    def test_six_steps_per_story_then_next(self):
        log = json.loads(subprocess.run(["node", "-e", JS, str(SITE / "bilingual.js")], capture_output=True, text=True, check=True).stdout)
        expected = []
        for i in range(1, 6):
            expected += [(f"en{i}", 0.7), (f"ar{i}", 1), (f"en{i}", 0.7), (f"ar{i}", 1), (f"en{i}", 1), (f"ar{i}", 1)]
        self.assertEqual([(x["url"], x["rate"]) for x in log], expected)
        self.assertEqual(len(log), 30)
        self.assertTrue(all(x["pitch"] for x in log))  # نبرة الصوت محفوظة

    def test_no_audio_generation_and_old_text_gone(self):
        src = (SITE / "bilingual.js").read_text(encoding="utf-8")
        for bad in ("speechSynthesis", "fetch(", "elevenlabs"):
            self.assertNotIn(bad, src)
        self.assertNotIn("5 مرات", src)


if __name__ == "__main__":
    unittest.main()
