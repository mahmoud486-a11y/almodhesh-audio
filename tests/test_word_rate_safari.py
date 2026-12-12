"""بطاقات كلمات الخبر: «بطيء» = 0.65 و«عادي» = 1.00 فعليًا حتى على Safari/iOS.

Safari قد يعيد playbackRate إلى defaultPlaybackRate عند تحميل الملف أو بدء تشغيله، فكانت السرعة المضبوطة قبل التحميل تضيع
ويُسمع «بطيء» مثل «عادي». هذا الاختبار يحاكي ذلك السلوك ويتحقق من السرعة الفعلية عند بدء الصوت ونهايته،
للكلمات المختارة آليًا (playWord) والكلمات المضافة يدويًا (audio-only.js)، مع الحفاظ على النبرة. لا توليد صوت ولا API.
"""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent / "site"

JS = r"""
const fs = require('fs'), vm = require('vm');
const app = fs.readFileSync(process.argv[1], 'utf8'), only = fs.readFileSync(process.argv[2], 'utf8');
const pick = name => { const m = app.match(new RegExp('^function ' + name + '\\(.*$', 'm')); if (!m) throw new Error(name); return m[0]; };
const made = [];
// عنصر صوت يتصرف مثل Safari/iOS: التحميل والتشغيل يعيدان السرعة إلى defaultPlaybackRate قبل أن يبدأ الصوت فعليًا
class SafariAudio {
  constructor(u) { this.url = u; this.h = {}; this._rate = 1; this._def = 1; this.preservesPitch = false; this.webkitPreservesPitch = false;
    this.engineRate = null; made.push(this); }
  get playbackRate() { return this._rate; } set playbackRate(v) { this._rate = v; this.fire('ratechange'); }
  get defaultPlaybackRate() { return this._def; } set defaultPlaybackRate(v) { this._def = v; this.fire('ratechange'); }
  addEventListener(e, f) { (this.h[e] = this.h[e] || []).push(f); }
  fire(e) { (this.h[e] || []).forEach(f => f()); }
  pause() {}
  play() {
    this.fire('play');
    this._rate = this._def; this.fire('loadedmetadata');   // Safari: التحميل يعيد السرعة الافتراضية
    this.fire('canplay');
    this._rate = this._def;                                 // ... وبدء التشغيل كذلك
    this.fire('playing');
    this.engineRate = this._rate;                           // السرعة التي يُسمع بها الصوت فعليًا
    this.pitch = this.preservesPitch && this.webkitPreservesPitch;
    return Promise.resolve();
  }
}
const ctx = { Audio: SafariAudio, activeKey: 'k', lessonWordAudio: { k: ['w0.mp3', 'w1.mp3'] }, activeHumanAudio: null,
  lessons: { k: { stories: [], words: [['alpha'], ['beta']] } }, lessonAudio: { k: [] }, document: { getElementById: () => null, body: { append() {} } },
  fetch: () => Promise.resolve({ ok: true, json: () => ({ words: { 'gamma': 'audio/words/gamma.mp3' } }) }),
  setTimeout, clearTimeout, stopPlayback() {}, SpeechSynthesisUtterance: function (t) { this.text = t; } };
ctx.window = ctx; ctx.speechSynthesis = { speak() {}, cancel() {} };
ctx.utter = (text, rate) => ({ text, rate });
vm.createContext(ctx);
vm.runInContext(pick('wordAudioUrl') + '\n' + pick('holdRate') + '\n' + pick('playWord') + '\nthis.holdRate = holdRate; this.playWord = playWord;', ctx);
vm.runInContext(only, ctx);
(async () => {
  await new Promise(r => setTimeout(r, 10));               // فهرس الكلمات (word-index.json)
  const out = [];
  for (const [label, run] of [
    ['auto-slow', () => ctx.playWord(0, 'alpha', .65)], ['auto-normal', () => ctx.playWord(0, 'alpha', 1)],
    ['custom-slow', () => ctx.playWord(5, 'gamma', .65)], ['custom-normal', () => ctx.playWord(5, 'gamma', 1)]]) {
    run(); await new Promise(r => setTimeout(r, 0));
    const a = made[made.length - 1];
    a.fire('ended');
    out.push({ label, url: a.url, engineRate: a.engineRate, rateAtEnd: a.playbackRate, pitch: a.pitch });
  }
  console.log(JSON.stringify(out));
})();
"""


@unittest.skipUnless(shutil.which("node"), "node غير متوفر")
class SafariWordRateTests(unittest.TestCase):
    def test_slow_and_normal_survive_safari_reset(self):
        out = subprocess.run(["node", "-e", JS, str(SITE / "app.js"), str(SITE / "audio-only.js")],
                             capture_output=True, text=True, check=True).stdout
        got = {r["label"]: r for r in json.loads(out)}
        for kind, url in (("auto", "w0.mp3"), ("custom", "audio/words/gamma.mp3")):   # الكلمة المضافة يدويًا تستعمل تسجيل ElevenLabs الموجود
            self.assertEqual(got[f"{kind}-slow"]["url"], url)
            self.assertEqual(got[f"{kind}-slow"]["engineRate"], 0.65)
            self.assertEqual(got[f"{kind}-slow"]["rateAtEnd"], 0.65)
            self.assertEqual(got[f"{kind}-normal"]["engineRate"], 1)
            self.assertEqual(got[f"{kind}-normal"]["rateAtEnd"], 1)
            self.assertTrue(got[f"{kind}-slow"]["pitch"] and got[f"{kind}-normal"]["pitch"])  # النبرة محفوظة

    def test_story_card_buttons_unchanged(self):
        src = (SITE / "story-cards.js").read_text(encoding="utf-8")
        self.assertIn('panel.querySelector(".sc-slow").onclick = () => playWord(index, en, .65);', src)
        self.assertIn('panel.querySelector(".sc-normal").onclick = () => playWord(index, en, 1);', src)
        self.assertIn('>🐢 بطيء</button><button type="button" class="sc-normal speak-word">🔊 عادي</button>', src)

    def test_no_new_audio_or_api(self):
        app = (SITE / "app.js").read_text(encoding="utf-8")
        helper = re.search(r"^function holdRate\(.*$", app, re.M).group(0)
        for bad in ("fetch(", "elevenlabs", "speechSynthesis"):
            self.assertNotIn(bad, helper)


if __name__ == "__main__":
    unittest.main()
