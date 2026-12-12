// يحمّل ملف المعاني والأمثلة السياقية الثابت (word-context.json) الذي يولّده GitHub Actions مسبقًا.
// لا مفتاح ولا طلب إلى أي خدمة خارجية: ملف ثابت من الموقع نفسه فقط.
(function () {
  if (typeof fetch !== "function" || typeof window === "undefined") return;
  window.almodheshWordContext = { store: null };
  fetch("word-context.json", { cache: "no-cache" }).then(r => (r.ok ? r.json() : null)).then(j => {
    if (j && j.lessons) { window.almodheshWordContext.store = j; window.dispatchEvent(new Event("almodhesh-word-context")); }
  }).catch(() => {});
})();
