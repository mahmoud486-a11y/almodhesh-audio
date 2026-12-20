// أرشيف بلا دروس بعد (بعد إعادة الضبط وقبل نشر أول درس جديد): رسالة هادئة بدل صفحة فارغة. لا يمسّ تقدّم المتعلم المحفوظ في المتصفح.
(function () {
  if (typeof emptyArchive === "undefined" || !emptyArchive) return;
  document.body.innerHTML = '<main><section class="view active"><div class="hero"><p class="eyebrow">المدهش</p>' +
    '<h1>أول درس جديد في الطريق</h1><p>بدأ أرشيف جديد بثلاثة أخبار يوميًا. سيظهر أول درس هنا تلقائيًا فور نشره، وتقدّمك وكلماتك المحفوظة باقية كما هي.</p></div></section></main>';
})();
