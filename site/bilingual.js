// «استمع بالتسلسل – إنجليزي وعربي»: لكل خبر على التوالي ثم الانتقال تلقائيًا إلى التالي:
//   1) الإنجليزية ببطء (0.70×)  2) العربية عادية  3) الإنجليزية ببطء (0.70×)  4) العربية عادية  5) الإنجليزية عادية  6) العربية عادية.
// - تسجيلات ElevenLabs الموجودة فقط (لا توليد جديد ولا صوت متصفح)؛ السرعة تتغير بالتشغيل مع الحفاظ على نبرة الصوت (preservesPitch).
// - عنصر صوت واحد طوال التسلسل + أزرار التحكم في شاشة القفل (Media Session) ليستمر الاستماع في الخلفية حيث يسمح الجهاز.
// يعتمد على متغيرات app.js العامة: activeKey, activeStories, lessonAudio, stopPlayback, activeHumanAudio, playlistRun.
(function () {
  const SLOW = 0.7;
  const STEPS = [["en", SLOW], ["ar", 1], ["en", SLOW], ["ar", 1], ["en", 1], ["ar", 1]];
  const all20 = document.getElementById("playAll20");
  if (!all20) return;
  const button = document.createElement("button");
  button.id = "playBilingual5";
  button.type = "button";
  button.className = "play-all-20";
  button.textContent = "🔊 استمع بالتسلسل – إنجليزي وعربي";
  all20.after(button);

  const player = new Audio();
  player.preload = "auto";
  player.preservesPitch = true;          // الحفاظ على نبرة الصوت عند تغيير السرعة
  player.mozPreservesPitch = true;
  player.webkitPreservesPitch = true;
  let playing = false, run = 0, queue = [], pos = 0;

  function notice(text) {
    let el = document.getElementById("audioNotice");
    if (!el) {
      el = document.createElement("div");
      el.id = "audioNotice";
      el.className = "audio-notice";
      el.setAttribute("role", "status");
      document.body.append(el);
    }
    el.textContent = text;
    el.hidden = false;
    clearTimeout(notice.t);
    notice.t = setTimeout(() => { el.hidden = true; }, 3000);
  }

  function reset() {
    playing = false;
    button.classList.remove("playing");
    if ("mediaSession" in navigator) navigator.mediaSession.playbackState = "none";
  }

  // أي إيقاف من أزرار التطبيق (استمع، بطيء، ×20 ...) يوقف هذا التسلسل أيضًا
  const appStop = stopPlayback;
  stopPlayback = function () { appStop(); if (playing) { player.pause(); reset(); } };

  function setMedia(item) {
    if (!("mediaSession" in navigator) || typeof MediaMetadata === "undefined") return;
    navigator.mediaSession.metadata = new MediaMetadata({
      title: `${item.topic} · ${item.lang === "ar" ? "العربية" : "English"}`,
      artist: "المدهش – Almodhesh",
      album: `استماع ثنائي اللغة · الخبر ${item.story}/${activeStories.length} · الخطوة ${item.step}/${STEPS.length}`,
      artwork: [{ src: "icons/icon-512.png", sizes: "512x512", type: "image/png" }]
    });
    navigator.mediaSession.playbackState = "playing";
  }

  function playNext(myRun) {
    if (myRun !== run || !playing) return;
    if (pos >= queue.length) { reset(); activeHumanAudio = null; return; }
    const item = queue[pos++];
    activeHumanAudio = player;          // زر «توقيف مؤقت» الموجود يعمل على هذا الصوت
    player.defaultPlaybackRate = item.rate;   // تحميل ملف جديد يعيد السرعة الافتراضية، فنضبطها قبل المصدر وبعده
    player.src = item.url;
    player.playbackRate = item.rate;
    player.preservesPitch = true;
    setMedia(item);
    player.play().catch(() => { reset(); notice("تعذّر تشغيل الصوت. اضغط الزر مرة أخرى."); });
  }
  player.addEventListener("ended", () => playNext(run));
  player.addEventListener("error", () => playNext(run)); // ملف ناقص: يُتجاوز دون صوت بديل

  if ("mediaSession" in navigator) {
    const ms = navigator.mediaSession;
    try {
      ms.setActionHandler("play", () => { if (playing) { player.play(); ms.playbackState = "playing"; } });
      ms.setActionHandler("pause", () => { player.pause(); ms.playbackState = "paused"; });
      ms.setActionHandler("stop", () => stopPlayback());
    } catch {}
  }

  button.onclick = () => {
    if (playing) { stopPlayback(); return; }
    const arabic = (typeof lessonArabicAudio !== "undefined" && lessonArabicAudio[activeKey]) || [];
    const english = lessonAudio[activeKey] || [];
    if (!arabic.some(Boolean)) { notice("الاستماع بالإنجليزية والعربية متاح في الدروس الجديدة."); return; }
    stopPlayback();
    queue = [];
    activeStories.forEach((st, i) => {
      STEPS.forEach(([lang, rate], k) => {
        const url = lang === "en" ? english[i] : arabic[i];
        if (url) queue.push({ url, lang, rate, topic: st.topic, story: i + 1, step: k + 1 }); // ملف ناقص: تُتجاوز الخطوة فقط
      });
    });
    pos = 0;
    run++;
    playing = true;
    button.classList.add("playing");
    playNext(run);
  };
})();
