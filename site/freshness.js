// لا يُعرَض خبر قديم على أنه خبر اليوم: إن كان الدرس المعروض أقدم من تاريخ اليوم (بتوقيت أوتاوا) يظهر تنبيه صريح.
// يستعمل نفس تنسيق شريط التحديث الموجود (بلا ألوان ولا خطوط جديدة).
(function () {
  const TZ = "America/Toronto";
  function today(now) {
    try { return new Intl.DateTimeFormat("en-CA", { timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit" }).format(now || new Date()); }
    catch (e) { return ""; }
  }
  // true فقط إذا كان تاريخ الدرس أقدم صراحةً من اليوم؛ أي تعذّر في التاريخ = لا تنبيه (لا تنبيه خاطئ)
  function isStale(lessonDate, todayDate) {
    return /^\d{4}-\d{2}-\d{2}$/.test(lessonDate || "") && /^\d{4}-\d{2}-\d{2}$/.test(todayDate || "") && lessonDate < todayDate;
  }
  if (typeof module !== "undefined") module.exports = { isStale, today };
  if (typeof document === "undefined" || typeof lessonDate === "undefined") return;
  function show() {
    const old = document.getElementById("freshnessBanner");
    const stale = isStale(lessonDate, today());
    if (!stale) { if (old) old.remove(); return; }
    if (old) return;
    const hero = document.querySelector("#today .hero");
    if (!hero) return;
    const label = (typeof lessons !== "undefined" && lessons[lessonDate] && lessons[lessonDate].date) || lessonDate;
    const el = document.createElement("aside");
    el.id = "freshnessBanner";
    el.className = "install-banner";
    el.setAttribute("role", "status");
    el.innerHTML = '<div class="install-text"><strong>درس اليوم لم يُنشر بعد</strong><span></span></div>';
    el.querySelector("span").textContent = "الدرس المعروض هو آخر درس منشور (" + label + ") وليس أخبار اليوم. سيظهر درس اليوم تلقائيًا فور نشره.";
    hero.after(el);
  }
  show();
  document.addEventListener("visibilitychange", () => { if (!document.hidden) show(); });
})();
