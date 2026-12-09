// أزرار صوت الخبر الثلاثة، لكل زر تشغيل/إيقاف مؤقت/استئناف متكامل:
//   «استمع» مرة بسرعة 1.0 | «بطيء ×4» أربع مرات بسرعة 0.70 | «عادي ×10» عشر مرات بسرعة 1.0.
// الضغطة الأولى تبدأ، الثانية توقف مؤقتًا، الثالثة تكمل من الموضع نفسه دون تصفير عدّاد التكرار. زر آخر يوقف السابق.
// تسجيلات ElevenLabs الموجودة فقط (لا توليد ولا صوت متصفح) مع الحفاظ على نبرة الصوت.
// يعتمد على متغيرات app.js العامة: activeKey, activeStories, current, lessonAudio, stopPlayback, activeHumanAudio.
(function () {
  const MODES = { play: { rate: 1, times: 1, label: "استمع" }, slow: { rate: 0.7, times: 4, label: "بطيء ×4" }, normal10: { rate: 1, times: 10, label: "عادي ×10" } };
  const buttons = Object.fromEntries(Object.keys(MODES).map(id => [id, document.getElementById(id)]));
  if (!Object.values(buttons).every(Boolean)) return;
  let audio = null, mode = null, left = 0, state = "idle"; // state: idle | playing | paused

  function paint() {
    Object.entries(buttons).forEach(([id, b]) => {
      const on = id === mode && state === "playing";
      b.textContent = `${on ? "⏸" : "▶"} ${MODES[id].label}`;
      b.classList.toggle("playing", id === mode && state !== "idle");
      b.setAttribute("aria-pressed", String(id === mode && state === "playing"));
    });
  }
  function reset() {
    if (audio) { audio.onended = audio.onerror = null; audio = null; }
    mode = null; left = 0; state = "idle"; paint();
  }
  // أي إيقاف من بقية التطبيق (تغيير الخبر، تشغيل كلمة، التسلسل الثنائي ...) يصفّر هذه الأزرار أيضًا
  const appStop = stopPlayback;
  stopPlayback = function () { appStop(); if (state !== "idle") reset(); };

  function start(id) {
    stopPlayback();
    const url = lessonAudio[activeKey] && lessonAudio[activeKey][current];
    if (!url) { speechSynthesis.speak(utter(activeStories[current].en, MODES[id].rate)); return; } // يظهر إشعار «التسجيل غير متوفر»
    const a = new Audio(url);
    audio = a; mode = id; left = MODES[id].times; state = "playing";
    activeHumanAudio = a;                 // أزرار التطبيق الأخرى تتعرف عليه وتوقفه
    a.preservesPitch = a.mozPreservesPitch = a.webkitPreservesPitch = true;
    a.playbackRate = MODES[id].rate;
    a.onended = () => {
      if (audio !== a) return;
      left--;
      if (left > 0) { a.currentTime = 0; a.playbackRate = MODES[id].rate; a.play().catch(finish); }
      else finish();
    };
    a.onerror = () => { if (audio === a) finish(); };
    a.play().catch(finish);
    paint();
  }
  function finish() {
    if (activeHumanAudio === audio) activeHumanAudio = null;
    reset();
  }
  function tap(id) {
    if (id !== mode || state === "idle") { start(id); return; }
    if (state === "playing") { audio.pause(); state = "paused"; }
    else { state = "playing"; audio.play().catch(finish); }
    paint();
  }
  Object.entries(buttons).forEach(([id, b]) => { b.onclick = () => tap(id); });
  paint();
})();
