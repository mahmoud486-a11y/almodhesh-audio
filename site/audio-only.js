// صوت ElevenLabs فقط: يمنع صوت المتصفح/الجهاز نهائيًا.
// أي محاولة من التطبيق لاستخدام صوت المتصفح تُحوَّل إلى تسجيل ElevenLabs المطابق للنص (بالسرعة والتكرار نفسيهما)،
// وإن لم يوجد تسجيل لا يُشغَّل أي صوت بديل، وتظهر رسالة قصيرة.
// يعتمد على متغيرات app.js العامة: lessons, lessonAudio, lessonWordAudio, activeHumanAudio.
(function () {
  if (!("speechSynthesis" in window)) return;
  const norm = t => (t || "").trim().toLowerCase();
  const recordings = new Map();
  Object.keys(lessons).forEach(key => {
    (lessons[key].stories || []).forEach((s, i) => { const u = lessonAudio[key]?.[i]; if (u && !recordings.has(norm(s.en))) recordings.set(norm(s.en), u); });
    (lessons[key].words || []).forEach((w, i) => { const u = lessonWordAudio[key]?.[i]; if (u && !recordings.has(norm(w[0]))) recordings.set(norm(w[0]), u); });
  });

  // فهرس تسجيلات كلمات الأخبار (يبنيه word_audio.py في Actions): كلمة ← ملف. يُجلب دائمًا بإعادة تحقق كي يظهر ما أُضيف بعد النشر.
  // وجوده اختياري: إن تعذّر تحميله يبقى ما سبق من تسجيلات الدروس. لا يُستخدم صوت المتصفح في أي حال.
  fetch("audio/word-index.json", { cache: "no-cache" })
    .then(r => (r.ok ? r.json() : null))
    .then(j => { if (j && j.words) Object.keys(j.words).forEach(k => { if (!recordings.has(k)) recordings.set(k, j.words[k]); }); })
    .catch(() => {});
  const lookup = t => { const n = norm(t).replace(/\u2019/g, "'"); return recordings.get(n) || recordings.get(n.replace(/'s$/, "")); };

  let timer = null;
  function notice() {
    let el = document.getElementById("audioNotice");
    if (!el) {
      el = document.createElement("div");
      el.id = "audioNotice";
      el.className = "audio-notice";
      el.setAttribute("role", "status");
      document.body.append(el);
    }
    el.textContent = "تسجيل هذا النص غير متوفر حاليًا.";
    el.hidden = false;
    clearTimeout(timer);
    timer = setTimeout(() => { el.hidden = true; }, 2600);
  }

  // نقرة واحدة على أي كلمة إنجليزية في العنوان أو الخبر: يُشغَّل تسجيل ElevenLabs الأمريكي فورًا (لا نقرة ثانية) ويظهر المعنى السياقي
  // وخيار الإضافة للكروت. تسجيل الكلمة إن لم يوجد: رسالة قصيرة فقط، ولا صوت متصفح أبدًا.
  if (typeof chooseWord === "function") {
    const appChoose = chooseWord;
    chooseWord = function (word) {
      appChoose(word);
      try { if (typeof stopPlayback === "function") stopPlayback(); } catch (e) {}
      const url = lookup(word);
      if (!url) { notice(); return; }
      const audio = new Audio(url);
      activeHumanAudio = audio;
      if (typeof holdRate === "function") holdRate(audio, 1); else { audio.playbackRate = 1; audio.preservesPitch = true; }
      audio.onended = () => { if (activeHumanAudio === audio) activeHumanAudio = null; };
      audio.onerror = () => { if (activeHumanAudio === audio) activeHumanAudio = null; notice(); };
      audio.play().catch(() => notice());
    };
  }

  speechSynthesis.speak = function (u) {
    const url = lookup(u && u.text);
    if (!url) { notice(); return; }
    const audio = new Audio(url);
    activeHumanAudio = audio;
    const rate = (u && u.rate) || 1;                 // holdRate (app.js): يثبّت السرعة على Safari/iOS ويحافظ على النبرة
    if (typeof holdRate === "function") holdRate(audio, rate); else { audio.playbackRate = rate; audio.preservesPitch = true; }
    audio.onended = () => { if (activeHumanAudio === audio) activeHumanAudio = null; if (u && u.onend) u.onend(); };
    audio.onerror = () => { if (activeHumanAudio === audio) activeHumanAudio = null; notice(); };
    audio.play().catch(() => notice());
  };
})();
