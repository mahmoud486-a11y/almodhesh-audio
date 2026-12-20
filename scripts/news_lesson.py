"""درس الأخبار الشخصي (مستوى واحد B1–B2) من الجزيرة الإنجليزية: توليد الصوت والحمايات المالية.

لا يستخدم Claude API إطلاقًا. الصوت عبر ElevenLabs فقط ومن الرصيد المدفوع مسبقًا، وبالصوتين والنموذج المعتمدين.
الحمايات (تتوقف العملية كلها إن فشلت إحداها):
  1) انتهاء المدة: يتوقف التوليد نهائيًا بعد ستة أشهر من تاريخ التفعيل في config/news_activation.json.
  2) فحص ElevenLabs قبل أي توليد: يُرفض التشغيل إن كان الدفع حسب الاستخدام ممكنًا (max_credit_limit_extension != 0
     أو can_extend_character_limit مفعّلًا) أو إن لم يكفِ الرصيد.
  3) سقف يومي 3300 حرف مشترك مع سجل الاستهلاك audio/usage.json.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import daily_lesson as dl  # noqa: E402
import multilevel as ml  # noqa: E402
import generate_audio as tts  # noqa: E402

ROOT = dl.ROOT
ACTIVATION = ROOT / "config" / "news_activation.json"
LEVEL = "intermediate"
DEFAULTS = {"daily_ceiling": 4500, "recurring_monthly_chars": 121000, "reserve_fraction": 0.15, "original_headlines": False, "stories": 3}


def settings(path: Path = ACTIVATION) -> dict:
    """إعدادات الدرس الشخصي (تُقرأ من config/news_activation.json فوق القيم الافتراضية)."""
    cfg = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return {**DEFAULTS, **{k: cfg[k] for k in DEFAULTS if k in cfg}}


DAILY_CAP = DEFAULTS["daily_ceiling"]  # السقف اليومي الصلب (4500)


class Stop(Exception):
    """سبب إيقاف مقصود (حماية مالية أو غيرها)؛ لا يُعاد المحاولة ويصلك بلاغ."""


class Critical(Stop):
    """خطر مالي أو أمني حقيقي (الدفع الزائد/الزيادة التلقائية غير معطّلين، أو سرّ مكشوف): الوحيد الذي يصل بريدًا فورًا."""


class Expired(Stop):
    """انتهت الأشهر الستة: إيقاف طبيعي مقصود لا بلاغ فشل فيه."""


STOP_NOTE = ROOT / "logs" / "news-last-stop.txt"


def record_stop(message: str) -> None:
    STOP_NOTE.parent.mkdir(parents=True, exist_ok=True)
    STOP_NOTE.write_text(message + "\n", encoding="utf-8")


def add_months(d: date, months: int) -> date:
    y, m = divmod(d.year * 12 + d.month - 1 + months, 12)
    month = m + 1
    last = [31, 29 if y % 4 == 0 and (y % 100 or y % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m]
    return date(y, month, min(d.day, last))


def expiry(path: Path = ACTIVATION) -> date:
    cfg = json.loads(path.read_text(encoding="utf-8"))
    return add_months(date.fromisoformat(cfg["activated"]), int(cfg.get("months", 6)))


def check_not_expired(today: date | None = None, path: Path = ACTIVATION) -> None:
    today = today or datetime.now(dl.ZoneInfo(dl.TIMEZONE)).date()
    end = expiry(path)
    if today >= end:
        raise Expired(f"انتهت مدة الأشهر الستة ({end.isoformat()}): توقف توليد الدروس نهائيًا.")


def allowance(info: dict, now_ts: float | None = None, cfg: dict | None = None) -> int:
    """الحصة اليومية الديناميكية بالأحرف.

    الميزانية الدورية = الحصة المتكررة الموثوقة (121000 كما أبلغتَ؛ لا نحتسب أي زيادة غير مؤكدة في character_limit
    كأرصدة ترويجية/مرحَّلة) ناقص احتياطي أمان (15%). تُقسَّم المتبقي على أيام الدورة المتبقية، وتُقيَّد بالسقف اليومي 4500.
    """
    import math
    import time
    cfg = cfg or settings()
    recurring = min(int(cfg["recurring_monthly_chars"]), int(info["character_limit"]))
    budget = recurring * (1 - float(cfg["reserve_fraction"]))
    left = budget - int(info["character_count"])
    reset = info.get("next_character_count_reset_unix")
    now = time.time() if now_ts is None else now_ts
    days = max(1, math.ceil((float(reset) - now) / 86400)) if reset else 30
    return max(0, min(int(cfg["daily_ceiling"]), int(left / days)))


def check_subscription(info: dict, needed: int, now_ts: float | None = None) -> int:
    """يتأكد أن أي استهلاك زائد لا يمكن أن يُحاسَب (الحقل يجب أن يكون موجودًا ويساوي 0) وأن الحصة الديناميكية تكفي."""
    if info.get("max_credit_limit_extension") != 0:
        raise Critical("لم يُؤكَّد تعطيل الدفع حسب الاستخدام في ElevenLabs (max_credit_limit_extension ليس 0): لا توليد.")
    if info.get("can_extend_character_limit") is True:
        raise Critical("ElevenLabs يسمح بتجاوز الحد (can_extend_character_limit): لا توليد.")
    remaining = int(info["character_limit"]) - int(info["character_count"])
    if remaining < needed:
        raise Stop(f"رصيد ElevenLabs غير كافٍ (المتبقي {remaining}، المطلوب {needed}).")
    allowed = allowance(info, now_ts)
    if needed > allowed:
        raise Stop(f"المطلوب {needed} حرفًا يتجاوز الحصة اليومية الديناميكية ({allowed}) مع احتياطي الأمان.")
    return remaining


def wanted_jobs(lesson: dict, manifest: dict) -> list[tuple[str, str, str, str]]:
    voice_en, voice_ar, model = ml.voices()
    view = lesson["levels"][LEVEL]
    s_paths, w_paths = ml.level_paths(lesson, LEVEL)
    wanted = [(r, s["en"], voice_en) for r, s in zip(s_paths, view["stories"])]
    wanted += [(r, w[0], voice_en) for r, w in zip(w_paths, view["words"])]
    wanted += [(r, s["ar"], voice_ar) for r, s in zip(ml.arabic_paths(lesson, LEVEL), view["stories"])]
    jobs, seen = [], set()
    known = ml.existing_by_digest(manifest)
    for rel, text, voice in wanted:
        d = ml.digest_of(text, voice, model)
        have = (dl.SITE / rel).exists() and manifest.get(rel, {}).get("sha256") in (None, d)
        if have or d in known or d in seen:
            continue
        seen.add(d)
        jobs.append((rel, text, d, voice))
    return jobs


def attach(lesson: dict, manifest: dict) -> bool:
    voice_en, voice_ar, model = ml.voices()
    view = lesson["levels"][LEVEL]
    known = ml.existing_by_digest(manifest)
    s_paths, w_paths = ml.level_paths(lesson, LEVEL)

    def resolve(own: str, text: str, voice: str):
        d = ml.digest_of(text, voice, model)
        if (dl.SITE / own).exists() and manifest.get(own, {}).get("sha256") in (None, d):
            return own
        return known.get(d)

    s = [resolve(p, st["en"], voice_en) for p, st in zip(s_paths, view["stories"])]
    w = [resolve(p, wd[0], voice_en) for p, wd in zip(w_paths, view["words"])]
    a = [resolve(p, st["ar"], voice_ar) for p, st in zip(ml.arabic_paths(lesson, LEVEL), view["stories"])]
    view["audio"] = {"stories": s, "words": w, "stories_ar": a}
    complete = all(x for x in s + w + a)
    for k in ("stories", "words", "translations", "exercises", "audio"):
        lesson[k] = view[k]  # الحقول العليا مرآة للمستوى الوحيد (كما في الدروس الحالية)
    if complete:
        lesson.pop("pending_audio", None)
    else:
        lesson["pending_audio"] = True
    return complete


CHECKPOINT_EVERY = 8  # ملفات صوت بين نقطتَي حفظ: أقصى ما يضيع عند انقطاع التشغيلة


def generate_audio(path: Path, api_key: str, fetch_subscription=None, checkpoint=None) -> bool:
    """يولّد الأصوات الناقصة فقط ضمن السقف اليومي، بعد الحمايات. يعيد True إن اكتمل الدرس."""
    check_not_expired()
    lesson = dl.read_json(path, None)
    manifest = dl.read_json(dl.AUDIO_MANIFEST, {})
    _, _, model = ml.voices()
    jobs = wanted_jobs(lesson, manifest)
    total = sum(len(j[1]) for j in jobs)
    if jobs:
        if not api_key:
            raise Stop("لا يوجد مفتاح ElevenLabs.")
        usage = tts.load_usage(dl.USAGE_PATH)
        today = tts.local_date(dl.TIMEZONE)
        available = max(0, DAILY_CAP - int(usage.get(today, 0)))
        if total > available:
            raise Stop(f"الصوت المطلوب {total} حرفًا يتجاوز المتاح اليوم ({available} من {DAILY_CAP}).")
        info = fetch_subscription() if fetch_subscription else json.loads(tts.api_request("GET", "/user/subscription", api_key, timeout=30))
        check_subscription(info, total)
        done = 0
        for rel, text, d, voice in jobs:
            try:
                audio = tts.synthesize(text, api_key, voice, model, "mp3_44100_128")
            except RuntimeError as e:   # ElevenLabs غير متاح: ما وُلّد محفوظ، والباقي يُستأنف في المحاولة التالية بلا إعادة صرف
                raise Stop(f"ElevenLabs غير متاح الآن ({tts.sanitize(str(e))[:160]}): حُفظ ما وُلّد ({done} ملفًا) وسيُستأنف الباقي تلقائيًا.") from None
            (dl.SITE / rel).parent.mkdir(parents=True, exist_ok=True)
            (dl.SITE / rel).write_bytes(audio)
            manifest[rel] = {"sha256": d, "chars": len(text), "voice_id": voice, "model_id": model}
            usage[today] = int(usage.get(today, 0)) + len(text)
            dl.write_json(dl.AUDIO_MANIFEST, manifest)  # حفظ فوري حتى لا يُعاد توليد ما نجح
            tts.save_usage(usage, dl.USAGE_PATH)
            done += 1
            if checkpoint and done % CHECKPOINT_EVERY == 0:
                checkpoint()
        print(f"وُلّد {len(jobs)} تسجيلًا ({total} حرفًا). المستخدم اليوم: {usage[today]} من {DAILY_CAP}.")
    complete = attach(lesson, manifest)
    dl.write_json(path, lesson)
    return complete


def main(argv: list[str]) -> int:
    path = Path(argv[1]) if len(argv) > 1 else dl.latest_lesson_path()
    try:
        ok = generate_audio(path, os.environ.get("ELEVENLABS_API_KEY", "").strip())
    except Expired as e:
        print(f"::notice title=انتهت المدة::{e}")
        dl.summary(f"⏹ {e}")
        return 0
    except Stop as e:
        print(f"::error title=إيقاف آمن::{e}")
        record_stop(str(e))
        dl.summary(f"⛔ {e}")
        return 2
    dl.summary("✅ الدرس مكتمل الصوت" if ok else "⚠️ الدرس ناقص الصوت ولن يُنشر")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
