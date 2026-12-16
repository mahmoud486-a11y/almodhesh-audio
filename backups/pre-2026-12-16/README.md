# نسخة احتياطية قبل إعادة الضبط (16 ديسمبر 2026)

تحتوي كل دروس site/lessons قبل بدء رحلة التعلّم الرسمية في 2026-12-16، وملف latest.json كما كان.
الوسم `backup-pre-reset-2026-12-16` يشير إلى آخر commit قبل الحذف (يحوي كل شيء بما فيه الصوت).

للاسترجاع: انسخ ملفات lessons/*.json (عدا _base-translations.json إن لم تُرد تغييره) إلى site/lessons/،
ثم غيّر `start` في config/archive.json إلى تاريخ أقدم، ثم شغّل `python scripts/build_site_data.py --apply`.
ملفات الصوت (site/audio) وفهارسها وأمثلة الكلمات وسجلات الصرف لم تُحذف ولم تُصفَّر.
