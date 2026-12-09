"""أزرار الخبر الثلاثة: استمع / بطيء ×4 / عادي ×10 مع تشغيل وإيقاف مؤقت واستئناف دون تصفير العدّاد."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent / "site"

JS = r"""
const fs = require('fs'), vm = require('vm');
const code = fs.readFileSync(process.argv[1], 'utf8');
const made = [];
class Audio { constructor(u) { this.url = u; this.paused = true; this.playbackRate = 1; this.currentTime = 0; this.plays = 0; made.push(this); }
  play() { this.paused = false; this.plays++; return Promise.resolve(); } pause() { this.paused = true; } }
const mk = id => ({id, textContent: '', classList: {toggle() {}}, setAttribute() {}});
const btns = {play: mk('play'), slow: mk('slow'), normal10: mk('normal10')};
const spoken = [];
const ctx = {Audio, document: {getElementById: id => btns[id] || null}, activeKey: 'k', current: 0,
  activeStories: [{en: 'x', topic: 't'}], lessonAudio: {k: ['en1.mp3']}, activeHumanAudio: null,
  stopPlayback() { ctx.activeHumanAudio = null; }, speechSynthesis: {speak: u => spoken.push(u)}, utter: (t, r) => ({t, r})};
ctx.window = ctx; vm.createContext(ctx); vm.runInContext(code, ctx);
const res = {};
const finishOnce = a => a.onended();
// 1) استمع: مرة واحدة ثم توقف تلقائي
btns.play.onclick(); res.playStart = [btns.play.textContent, made[0].playbackRate, made[0].paused];
finishOnce(made[0]); res.playEnd = [btns.play.textContent, ctx.activeHumanAudio];
// 2) بطيء ×4: توقف مؤقت واستئناف دون تصفير العدّاد، ثم 4 تشغيلات بالضبط
btns.slow.onclick(); const s = made[1]; res.slowRate = s.playbackRate; res.slowIcon = btns.slow.textContent;
finishOnce(s); finishOnce(s);                      // انتهى تكرار 1 و2
btns.slow.onclick(); res.paused = [s.paused, btns.slow.textContent];
s.currentTime = 1.5; btns.slow.onclick(); res.resumed = [s.paused, btns.slow.textContent, s.currentTime, made.length];
finishOnce(s); res.afterThird = btns.slow.textContent; finishOnce(s);   // 3 و4
res.slowPlays = s.plays; res.slowEnd = btns.slow.textContent;
// 3) عادي ×10
btns.normal10.onclick(); const n = made[2]; res.n10rate = n.playbackRate;
for (let i = 0; i < 9; i++) finishOnce(n);
res.n10mid = [n.plays, btns.normal10.textContent]; finishOnce(n); res.n10plays = n.plays; res.n10end = btns.normal10.textContent;
// 4) زر آخر يوقف السابق
btns.slow.onclick(); const a = made[3]; btns.normal10.onclick(); res.switched = [a.onended === null, btns.slow.textContent, btns.normal10.textContent, made.length];
// 5) إيقاف خارجي (تغيير الخبر) يصفّر
ctx.stopPlayback(); res.afterStop = [btns.normal10.textContent, btns.slow.textContent];
console.log(JSON.stringify(res));
"""


@unittest.skipUnless(shutil.which("node"), "node غير متوفر")
class StoryControlTests(unittest.TestCase):
    def test_behaviour(self):
        r = json.loads(subprocess.run(["node", "-e", JS, str(SITE / "story-controls.js")], capture_output=True, text=True, check=True).stdout)
        self.assertEqual(r["playStart"], ["⏸ استمع", 1, False])
        self.assertEqual(r["playEnd"], ["▶ استمع", None])
        self.assertEqual(r["slowRate"], 0.7)
        self.assertEqual(r["slowIcon"], "⏸ بطيء ×4")
        self.assertEqual(r["paused"], [True, "▶ بطيء ×4"])
        self.assertEqual(r["resumed"], [False, "⏸ بطيء ×4", 1.5, 2])      # من الموضع نفسه، ولا عنصر صوت جديد
        self.assertEqual(r["afterThird"], "⏸ بطيء ×4")                     # لم يتوقف بعد التكرار الثالث
        self.assertEqual(r["slowPlays"], 5)                                # 4 تكرارات + استئناف واحد؛ العدّاد لم يُصفَّر
        self.assertEqual(r["slowEnd"], "▶ بطيء ×4")
        self.assertEqual(r["n10rate"], 1)
        self.assertEqual(r["n10mid"], [10, "⏸ عادي ×10"])
        self.assertEqual(r["n10plays"], 10)
        self.assertEqual(r["n10end"], "▶ عادي ×10")
        self.assertEqual(r["switched"][0:3], [True, "▶ بطيء ×4", "⏸ عادي ×10"])
        self.assertEqual(r["afterStop"], ["▶ عادي ×10", "▶ بطيء ×4"])

    def test_exactly_three_audio_buttons_and_no_new_audio(self):
        html = (SITE / "index.html").read_text(encoding="utf-8")
        row = html[html.index('<button id="play">'):html.index('<button id="done">')]
        self.assertEqual(row.count("<button"), 3)
        for gone in ("verySlow", "ultraSlow", "pauseResume", 'id="repeat"'):
            self.assertNotIn(gone, html)
        css = (SITE / "enhancements.css").read_text(encoding="utf-8")
        self.assertIn(".controls{flex-wrap:nowrap", css)  # الأزرار الأربعة في صف واحد
        src = (SITE / "story-controls.js").read_text(encoding="utf-8")
        for bad in ("fetch(", "elevenlabs", "XMLHttpRequest"):
            self.assertNotIn(bad, src)


if __name__ == "__main__":
    unittest.main()
