# نسخة احتياطية قبل إعادة الضبط (1 يناير 2027)

تحتوي دروس 20–30 ديسمبر 2026 (ثلاثة أخبار يوميًا) كما كانت في site/lessons، وملف latest.json (كان 2026-12-30).
لم يُحذف الصوت (site/audio) ولا فهرس تسجيلات الكلمات ولا القاموس (أُضيفت إليه ترجمات هذه الدروس في _base-translations.json)، ولم يتغيّر تقدّم المتعلم ولا الكروت المحفوظة.
النسخ الأقدم backups/pre-2026-12-16 وbackups/pre-2026-12-20 باقية كما هي.

للاسترجاع: انسخ lessons/*.json إلى site/lessons/، غيّر `start` في config/archive.json، ثم شغّل `python scripts/build_site_data.py`.
