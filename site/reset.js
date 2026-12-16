// بداية رحلة التعلّم الرسمية (16 ديسمبر 2026): تصفير تقدّم المتصفح مرة واحدة فقط (قصص مكتملة، كلمات محفوظة يدويًا، سجل المراجعة).
// يُحفظ ختم الإعادة في المتصفح نفسه فلا يتكرر. يبقى فقط: المستوى المختار وتأجيل تنبيه التثبيت. لا يمسّ محتوى أي درس.
(function () {
  const EPOCH = "2026-12-16-first-lesson", STAMP = "almodhesh-epoch";
  const KEEP = new Set(["almodhesh-level", "install-dismissed-until", STAMP]);
  function reset(storage) {
    try {
      if (storage.getItem(STAMP) === EPOCH) return false;
      const keys = [];
      for (let i = 0; i < storage.length; i++) keys.push(storage.key(i));
      keys.forEach(k => { if (!KEEP.has(k)) storage.removeItem(k); });
      storage.setItem(STAMP, EPOCH);
      return true;
    } catch (e) { return false; }
  }
  if (typeof module !== "undefined") module.exports = { reset, EPOCH };
  if (typeof localStorage !== "undefined") reset(localStorage);
})();
