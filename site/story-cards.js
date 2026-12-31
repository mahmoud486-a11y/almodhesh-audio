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
    const w = String(word || "").toLowerCase().replace(/[’‘]/g, "'").replace(/'s$/, "").trim();   // «minister’s» = «minister»
    if (!w) return false;
    const base = tokens(text);
    if (/\s/.test(w)) return ` ${base.join(" ")} `.includes(` ${tokens(w).join(" ")} `);
    // «nuclear-armed» تحتوي «nuclear» و«armed»: أجزاء الكلمة المركّبة تُعدّ كلمات أيضًا (كما يفعل فحص التوليد)
    const toks = base.flatMap(t => (t.includes("-") ? [t, ...t.split("-").filter(Boolean)] : [t]));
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
    const linked = new Map();                                              // الكلمة ← مجموعة الأخبار المرتبطة بها (يجوز أكثر من خبر)
    (links || []).forEach(l => { const k = String(l.en).toLowerCase(); if (!linked.has(k)) linked.set(k, new Set()); linked.get(k).add(l.story); });
    (customWords || []).forEach((w, i) => {
      const key = String((w && w[0]) || "").toLowerCase();
      if (!key || seen.has(key)) return;                                  // لا تكرار (مع كلمات الدرس ولا مع كلمة مضافة سابقًا)
      let homes = linked.get(key);
      if (!homes) {                                                        // قديمة بلا ارتباط: تُنسب فقط إذا وردت في خبر واحد بالضبط
        const hits = stories.map((st, n) => occurs(key, storyText(st)) ? n : -1).filter(n => n >= 0);
        homes = new Set(hits.length === 1 ? hits : []);
      }
      if (homes.has(storyIdx)) { seen.add(key); out.push({ index: (lessonWords || []).length + i, word: w, custom: true }); }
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
  function withContext(store, date, story, w, fallbackMeaning) {
    const c = contextFor(store, date, story, w && w[0]);
    if (c) return [w[0], c.m, c.e || "", c.a || ""];
    return fallbackMeaning ? [w[0], fallbackMeaning] : w;                  // معنى حُفظ عند الإضافة لهذا الخبر إن لم يتوفر سياق بعد
  }
  // إضافة كلمة موجودة أصلًا في الكروت (مضافة يدويًا) إلى خبر آخر: نضيف ارتباطًا جديدًا بهذا الخبر دون إدخال مكرر في البطاقات العامة.
  // نفس الخبر = تكرار (يتولاه سلوك التطبيق الأصلي). كلمات الدرس الأصلية تظهر أصلًا في كل خبر ترد فيه.
  function planAdd(o) {
    const k = ctxKey(o.word);
    if (!k || (o.lessonWords || []).some(w => ctxKey(w[0]) === k)) return { mode: "original" };
    const custom = (o.customWords || []).find(w => ctxKey(w[0]) === k);
    if (!custom || (o.listKeys || []).includes(k)) return { mode: "original" };
    const links = [...(o.links || [])];
    if (!links.some(l => ctxKey(l.en) === k)) {                           // نثبّت الخبر الأصلي المستنتج قبل إضافة خبر ثانٍ
      const hits = (o.stories || []).map((st, n) => occurs(k, storyText(st)) ? n : -1).filter(n => n >= 0);
      if (hits.length === 1) links.push({ en: custom[0], story: hits[0], date: o.date });
    }
    links.push({ en: custom[0], story: o.story, date: o.date, m: o.translation || "" });
    return { mode: "link", links };
  }
  if (typeof window !== "undefined") window.almodheshStoryWords = { occurs, wordsForStory, cardsForStory, contextFor, withContext, planAdd };
  if (typeof module !== "undefined") module.exports = { occurs, wordsForStory, cardsForStory, contextFor, withContext, planAdd };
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
      .map(c => {
        if (!c.custom) return c;
        const k = ctxKey(c.word[0]), l = readLinks().find(x => ctxKey(x.en) === k && x.story === current);
        return { ...c, word: withContext(ctxStore, activeKey, current, c.word, l && l.m) };
      });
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
      const k = ctxKey(word), inLesson = lessonWords().some(w => ctxKey(w[0]) === k);
      const c = inLesson ? null : contextFor(ctxStore, activeKey, current, word);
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
    panel.querySelector(".sc-slow").onclick = () => playWord(index, en, .65);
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
      const wordNow = typeof selectedCardWord === "string" ? selectedCardWord : "";
      const tr = ((document.getElementById("wordTranslation") || {}).value || "").trim();
      const plan = wordNow && tr ? planAdd({ word: wordNow, translation: tr, lessonWords: lessonWords(), customWords: customWords(), links: readLinks(),
        stories: activeStories, story, date: key, listKeys: list.map(c => ctxKey(c.word[0])) }) : { mode: "original" };
      if (plan.mode === "link") {                                          // كلمة معروفة تُضاف الآن إلى هذا الخبر بمعناها فيه
        writeLinks(plan.links); compute(); if (pos >= list.length) pos = 0; paint();
        const st = document.getElementById("addWordStatus"); if (st) st.textContent = "تمت إضافة الكلمة إلى بطاقات هذا الخبر ✓";
        return;
      }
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
