"""اختبارات معزولة عن بيانات الإنتاج وعن الشبكة والمفاتيح.

سبب الملف: تشغيلة 3–6 ديسمبر فشلت لأن الاختبارات كانت تنسخ site/ الحقيقي، فلما بقي درس 2 ديسمبر «بانتظار التدقيق»
في الإنتاج صار اختبار backfill يفشل ويمنع كل الدروس اللاحقة. الاختبارات الآن تبني موقعها المؤقت من الأرشيف الثابت
(الدروس حتى 26 نوفمبر) ونسخة ثابتة من درس 26 نوفمبر قبل الإصلاح، وأي درس أحدث في الإنتاج لا يؤثر عليها."""
from __future__ import annotations

import json
import os
import shutil
import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
FIXTURES = Path(__file__).resolve().parent / "fixtures"
FROZEN_LAST = "2026-11-26"  # آخر درس في الأرشيف الثابت المستخدم في الاختبارات
LESSON_1126_BEFORE_REPAIR = FIXTURES / "lesson-2026-11-26-before-repair.json"

SECRET_KEYS = ("ANTHROPIC_API_KEY", "ELEVENLABS_API_KEY", "GH_TOKEN", "GITHUB_TOKEN")


def freeze_site(site: Path) -> None:
    """يجمّد نسخة مؤقتة من الموقع: يزيل كل ما بعد 26 نوفمبر (دروسًا وصوتًا) ويثبّت درس 26 نوفمبر الأصلي ثم يعيد بناء بيانات الموقع."""
    import build_site_data
    lessons = site / "lessons"
    # الأرشيف الحقيقي بدأ من 16 ديسمبر؛ الاختبارات تستعيد الدروس القديمة من النسخة الاحتياطية لتبقى بيئتها الثابتة كما كانت
    for old in (ROOT / "backups" / "pre-2026-12-16" / "lessons").glob("20*.json"):
        if old.stem <= FROZEN_LAST and not (lessons / old.name).exists():
            shutil.copy(old, lessons / old.name)
    for path in list(lessons.glob("20*.json")):
        if path.stem > FROZEN_LAST:
            path.unlink()
    shutil.copy(LESSON_1126_BEFORE_REPAIR, lessons / f"{FROZEN_LAST}.json")
    audio = site / "audio"
    for folder in list(audio.glob("20*")):
        if folder.is_dir() and folder.name > FROZEN_LAST:
            shutil.rmtree(folder)
    manifest = audio / "manifest.json"
    if manifest.exists():
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data = {k: v for k, v in data.items() if not (k.split("/")[1:2] and k.split("/")[1] > FROZEN_LAST)}
        manifest.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    build_site_data.build(lessons, site / "lessons-data.js")


def block_network_and_secrets() -> None:
    """أي اتصال شبكي حقيقي أثناء الاختبارات يفشل فورًا، وتُزال مفاتيح الخدمات من البيئة."""
    for k in SECRET_KEYS:
        os.environ.pop(k, None)

    def refuse(*a, **k):
        raise RuntimeError("الاختبارات دون اتصال: ممنوع أي اتصال شبكي حقيقي")
    socket.socket.connect = refuse
    socket.create_connection = refuse


block_network_and_secrets()
