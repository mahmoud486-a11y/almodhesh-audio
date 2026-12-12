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
  // كلمات الخبر = كلمات الدرس الأصلية الواردة فيه + كلمات المستخدم المرتبطة به. الارتباط المحفوظ (links) هو المرجع؛
  // وللكلمات القديمة بلا ارتباط نستنتجه فقط إذا وردت في خبر واحد بالضبط (وإلا فلا ارتباط موثوق وتبقى في البطاقات العامة).
  function cardsForStory(stories, storyIdx, lessonWords, customWords, links) {
    const out = wordsForStory(stories[storyIdx], lessonWords).map(x => ({ index: x.index, word: x.word, custom: false }));
    const seen = new Set(out.map(c => c.word[0].toLowerCase()));
    const linked = new Map((links || []).map(l => [String(l.en).toLowerCase(), l.story]));
    (customWords || []).forEach((w, i) => {
      const key = String((w && w[0]) || "").toLowerCase();
      if (!key || seen.has(key)) return;                                  // لا تكرار (مع كلمات الدرس ولا مع كلمة مضافة سابقًا)
      let home = linked.get(key);
      if (home === undefined) {
        const hits = stories.map((st, n) => occurs(key, storyText(st)) ? n : -1).filter(n => n >= 0);
        home = hits.length === 1 ? hits[0] : -1;
      }
      if (home === storyIdx) { seen.add(key); out.push({ index: (lessonWords || []).length + i, word: w, custom: true }); }
    });
    return out;
  }
  // المعنى والمثال السياقيان (يُولَّدان مسبقًا في word-context.json): المفتاح = تاريخ الدرس + رقم الخبر + الكلمة كما وردت،
  // وليس الكلمة وحدها، فالكلمة نفسها قد يكون لها معنى مختلف في خبر آخر.
  const ctxKey = en => String(en || "").trim().toLowerCase().replace(/[’‘]/g, "'");
  function contextFor(store, date, story, en) {
    const lessons = store && store.lessons, byDate = lessons && lessons[date], byStory = byDate && byDate[String(story)];
    const e = byStory && Object.prototype.hasOwnProperty.call(byStory, ctxKey(en)) ? byStory[ctxKey(en)] : null;
    return e && e.m ? e : null;
  }
  // بطاقة كلمة مضافة يدويًا: [الكلمة، المعنى السياقي، المثال، ترجمته] إن وُجد السياق، وإلا ما حُفظ عند الإضافة كما هو
  function withContext(store, date, story, w) {
    const c = contextFor(store, date, story, w && w[0]);
    return c ? [w[0], c.m, c.e || "", c.a || ""] : w;
  }
  if (typeof window !== "undefined") window.almodheshStoryWords = { occurs, wordsForStory, cardsForStory, contextFor, withContext };
  if (typeof module !== "undefined") module.exports = { occurs, wordsForStory, cardsForStory, contextFor, withContext };
  if (typeof document === "undefined" || typeof lessons === "undefined") return;

  const host = document.createElement("div");
  host.id = "storyCards";
  host.className = "story-cards";
  const controls = document.querySelector(".lesson-card .controls");
  if (!controls) return;
  controls.after(host);

  let open = false, pos = 0, flipped = false, list = [], storyKey = "";
  const lessonWords = () => ((lessons[activeKey] || {}).words) || [];

  const LINKS = () => "story-words-" + activeKey;
  function readLinks() { try { return JSON.parse(localStorage.getItem(LINKS()) || "[]"); } catch (e) { return []; } }
  function writeLinks(a) { try { localStorage.setItem(LINKS(), JSON.stringify(a)); } catch (e) { /* التخزين غير متاح: تبقى الجلسة الحالية فقط */ } }
  const customWords = () => (typeof savedCustomWords === "function" ? savedCustomWords(activeKey) : []);
  let ctxStore = (typeof window !== "undefined" && window.almodheshWordContext && window.almodheshWordContext.store) || null;
  function compute() {
    list = cardsForStory(activeStories, current, lessonWords(), customWords(), readLinks())
      .map(c => c.custom ? { ...c, word: withContext(ctxStore, activeKey, current, c.word) } : c);
  }
  // الملف الثابت (مُولَّد داخل GitHub Actions) يحمّله word-context.js؛ إن لم يُحمَّل تبقى البطاقات كما هي.
  if (typeof window !== "undefined" && window.addEventListener) {
    window.addEventListener("almodhesh-word-context", () => { ctxStore = (window.almodheshWordContext || {}).store || null; compute(); paint(); });
  }
  // عند اختيار كلمة من نص خبر: إن وُجد لها معنى سياقي في هذا الخبر نعرضه (حتى لو لم يكن لها ترجمة في القاموس)
  if (typeof chooseWord === "function") {
    const appChoose = chooseWord;
    chooseWord = function (word) {
      appChoose(word);
      const known = activeWords.some(([en]) => String(en).toLowerCase() === String(word).toLowerCase());
      const c = known ? null : contextFor(ctxStore, activeKey, current, word);
      if (c) {
        document.getElementById("wordTranslation").value = c.m;
        document.getElementById("addWordToCards").disabled = false;
        document.getElementById("addWordStatus").textContent = "الترجمة جاهزة — اضغط لإضافتها إلى الكروت.";
      }
    };
  }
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

  // عند إضافة كلمة من نص خبر إلى الكروت: نربطها بالخبر الحالي وتاريخ الدرس ونحدّث عدّاد البطاقات فورًا (دون تحديث الصفحة ودون فتح اللوحة)
  const addBtn = document.getElementById("addWordToCards");
  if (addBtn && typeof addBtn.onclick === "function") {
    const original = addBtn.onclick;
    addBtn.onclick = function (ev) {
      const key = activeKey, story = current, before = customWords().length;
      const result = original.call(this, ev);                              // سلوك التطبيق الحالي كما هو (حفظ الكلمة وبطاقاتها العامة)
      const after = customWords();
      if (activeKey === key && after.length > before) {
        const added = after[after.length - 1], links = readLinks();
        if (!links.some(l => String(l.en).toLowerCase() === String(added[0]).toLowerCase())) {
          links.push({ en: added[0], story, date: key }); writeLinks(links);
        }
        compute();                                                            // يتحدّث العدّاد والرقم على الزر فورًا
        if (pos >= list.length) pos = 0;                                       // اللوحة المفتوحة تبقى كما هي، ولا تُفتح تلقائيًا
        paint();
      }
      return result;
    };
  }

  // كل عرض جديد للخبر (تبديل الخبر أو درس جديد) يبدأ جلسة جديدة
  const appRender = render;
  render = function () { appRender(); reset(); };
  reset();
})();
