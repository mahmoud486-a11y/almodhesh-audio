// «Flashcards – بطاقات الكلمات» أسفل كل خبر: بطاقات كلمات هذا الخبر فقط (من كلمات الدرس العشرين الموجودة، دون أي كلمة جديدة).
// المطابقة بحسب ورود الكلمة فعليًا في نص الخبر (عنوان + ملخص). الكلمة التي ترد في خبرين تظهر في الخبرين؛ ولا كلمة غير واردة تظهر.
// الصوت: playWord الموجود (تسجيلات ElevenLabs المحفوظة فقط). لا استدعاء API ولا توليد صوت.
// تُصفَّر الجلسة (طيّ اللوحة، أول بطاقة، الوجه الأمامي) عند تبديل الخبر أو فتح درس من الأرشيف.
(function () {
  const SUFFIXES = ["", "s", "es", "d", "ed", "ing", "ly", "er", "ers"];
  const tokens = text => (String(text || "").toLowerCase().replace(/[’‘]/g, "'").replace(/'s\b/g, "")
    .match(/[a-zà-ÿ]+(?:[-'][a-zà-ÿ]+)*/g)) || [];
  const storyText = s => (s && s.headline && s.summary) ? `${s.headline} ${s.summary}` : String((s && s.en) || "");

  // هل ترد الكلمة في نص الخبر؟ مطابقة كلمة كاملة (مع تصريفات بسيطة)، أو عبارة كاملة للكلمات المركّبة
  function occurs(word, text) {
    const w = String(word || "").toLowerCase().replace(/[’‘]/g, "'").trim();
    if (!w) return false;
    const toks = tokens(text);
    if (/\s/.test(w)) return ` ${toks.join(" ")} `.includes(` ${tokens(w).join(" ")} `);
    const forms = new Set(SUFFIXES.map(x => w + x));
    if (w.endsWith("s") && w.length > 3) forms.add(w.slice(0, -1));
    if (w.endsWith("y") && w.length > 3) { forms.add(w.slice(0, -1) + "ies"); forms.add(w.slice(0, -1) + "ied"); }
    if (w.endsWith("e")) { forms.add(w.slice(0, -1) + "ing"); forms.add(w + "d"); }
    return toks.some(t => forms.has(t));
  }
  // [{index, word}] بترتيب الدرس؛ index هو موضع الكلمة في قائمة الدرس (لملف صوتها)
  function wordsForStory(story, lessonWords) {
    const text = storyText(story), out = [];
    (lessonWords || []).forEach((w, index) => { if (w && w[0] && occurs(w[0], text)) out.push({ index, word: w }); });
    return out;
  }
  if (typeof window !== "undefined") window.almodheshStoryWords = { occurs, wordsForStory };
  if (typeof module !== "undefined") module.exports = { occurs, wordsForStory };
  if (typeof document === "undefined" || typeof lessons === "undefined") return;

  const host = document.createElement("div");
  host.id = "storyCards";
  host.className = "story-cards";
  const controls = document.querySelector(".lesson-card .controls");
  if (!controls) return;
  controls.after(host);

  let open = false, pos = 0, flipped = false, list = [], storyKey = "";
  const lessonWords = () => ((lessons[activeKey] || {}).words) || [];

  function compute() { list = wordsForStory(activeStories[current], lessonWords()); }
  function reset() { open = false; pos = 0; flipped = false; compute(); paint(); }

  function paint() {
    host.replaceChildren();
    const btn = document.createElement("button");
    btn.type = "button"; btn.className = "story-cards-btn";
    btn.setAttribute("aria-expanded", String(open));
    btn.textContent = `🃏 Flashcards – بطاقات الكلمات (${list.length})`;
    btn.disabled = list.length === 0;
    btn.onclick = () => { open = !open; pos = 0; flipped = false; paint(); };
    host.append(btn);
    if (!open || !list.length) return;
    const { index, word } = list[pos], [en, ar, exEn, exAr] = word;
    const panel = document.createElement("div");
    panel.className = "story-cards-panel";
    panel.innerHTML = `<div class="word-counter">البطاقة ${pos + 1} من ${list.length}</div>
      <div class="word${flipped ? " open" : ""}" tabindex="0" role="button" aria-label="اقلب البطاقة لرؤية الترجمة"><div class="word-inner">
        <div class="word-face word-front"><strong></strong><span class="word-hint">اضغط على البطاقة للترجمة</span></div>
        <div class="word-face word-back"><span></span><span class="word-hint">اضغط للعودة إلى الإنجليزية</span></div></div></div>
      <div class="word-controls story-cards-controls"><button type="button" class="sc-prev">السابق</button><button type="button" class="sc-slow slow-word">🐢 بطيء</button><button type="button" class="sc-normal speak-word">🔊 عادي</button><button type="button" class="sc-next">التالي</button></div>`;
    panel.querySelector(".word-front strong").textContent = en;
    panel.querySelector(".word-back span").textContent = ar;
    // الأمام: الكلمة + جملة المثال بالإنجليزية فقط. الخلف: معنى الكلمة بالعربية + ترجمة الجملة (محفوظة في الدرس؛ لا توليد).
    // الدروس القديمة بلا أمثلة تعرض الكلمة ومعناها فقط.
    if (exEn) {
      const front = panel.querySelector(".word-front"), back = panel.querySelector(".word-back");
      const e1 = document.createElement("span"); e1.className = "word-example"; e1.textContent = exEn;
      front.insertBefore(e1, front.querySelector(".word-hint"));
      if (exAr) {
        const e2 = document.createElement("span"); e2.className = "word-example-ar"; e2.textContent = exAr;
        back.insertBefore(e2, back.querySelector(".word-hint"));
      }
    }
    const card = panel.querySelector(".word");
    const flip = () => { flipped = !flipped; card.classList.toggle("open", flipped); };
    card.onclick = flip;
    card.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); flip(); } };
    // تسجيل ElevenLabs المحفوظ للكلمة نفسها؛ playWord يحافظ على النبرة (preservesPitch)
    panel.querySelector(".sc-slow").onclick = () => playWord(index, en, .70);
    panel.querySelector(".sc-normal").onclick = () => playWord(index, en, 1);
    panel.querySelector(".sc-prev").onclick = () => { stopPlayback(); pos = (pos - 1 + list.length) % list.length; flipped = false; paint(); };
    panel.querySelector(".sc-next").onclick = () => { stopPlayback(); pos = (pos + 1) % list.length; flipped = false; paint(); };
    host.append(panel);
  }

  // كل عرض جديد للخبر (تبديل الخبر أو درس جديد) يبدأ جلسة جديدة
  const appRender = render;
  render = function () { appRender(); reset(); };
  reset();
})();
