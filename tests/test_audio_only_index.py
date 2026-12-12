"""audio-only.js: فهرس كلمات الأخبار (يُجلب بلا كاش) والبحث المرن، دون أي صوت متصفح."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent / "site"

JS = r"""
const fs = require('fs'), vm = require('vm');
const code = fs.readFileSync(process.argv[1], 'utf8');
const made = [], fetched = [];
class Audio { constructor(u) { this.url = u; this.playbackRate = 1; made.push(this); } play() { return Promise.resolve(); } }
const els = {}; const mkEl = () => ({ style: {}, setAttribute() {}, hidden: true, textContent: '' });
const ctx = { Audio, lessons: { k: { stories: [{ en: 'A story.' }], words: [['border', 'x']] } }, lessonAudio: { k: ['s.mp3'] }, lessonWordAudio: { k: ['audio/k/border.mp3'] },
  activeHumanAudio: null,
  document: { getElementById: id => els[id] || null, createElement: () => { const e = mkEl(); return e; }, body: { append: e => { els.audioNotice = e; } } },
  fetch: (u, o) => { fetched.push([u, o]); return Promise.resolve({ ok: true, json: () => Promise.resolve({ words: { treaty: 'audio/words/treaty.mp3', iran: 'audio/words/iran.mp3', border: 'audio/words/WRONG.mp3' } }) }); },
  setTimeout, clearTimeout, speechSynthesis: { speak() { throw new Error('browser voice must never run'); } } };
ctx.window = ctx; ctx.window.speechSynthesis = ctx.speechSynthesis; vm.createContext(ctx); vm.runInContext(code, ctx);
setTimeout(() => {
  const say = (t, rate) => { ctx.speechSynthesis.speak({ text: t, rate }); };
  say('treaty', 0.7); say('Treaty', 1); say("Iran's", 1); say('Iran’s', 1); say('border', 1); say('unknownword', 1);
  console.log(JSON.stringify({ fetched, urls: made.map(a => [a.url, a.playbackRate, a.preservesPitch]), notice: els.audioNotice && els.audioNotice.textContent }));
}, 20);
"""


@unittest.skipUnless(shutil.which("node"), "node غير متوفر")
class AudioIndexTests(unittest.TestCase):
    def test_lookup_uses_index_slow_normal_pitch_and_no_browser_voice(self):
        out = subprocess.run(["node", "-e", JS, str(SITE / "audio-only.js")], capture_output=True, text=True, check=True)
        r = json.loads(out.stdout)
        self.assertEqual(r["fetched"], [["audio/word-index.json", {"cache": "no-cache"}]])
        self.assertEqual(r["urls"], [["audio/words/treaty.mp3", 0.7, True], ["audio/words/treaty.mp3", 1, True],
                                     ["audio/words/iran.mp3", 1, True], ["audio/words/iran.mp3", 1, True],
                                     ["audio/k/border.mp3", 1, True]])      # تسجيل الدرس له الأولوية على الفهرس
        self.assertIn("غير متوفر", r["notice"] or "")                       # كلمة بلا تسجيل: إشعار فقط، لا صوت بديل


if __name__ == "__main__":
    unittest.main()
