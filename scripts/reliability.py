"""الموثوقية: بوابة التشغيل، عدّاد المحاولات اليومي، نقاط الحفظ (checkpoints)، وسياسة بلاغ الفشل.

المبادئ (لا شيء منها يغيّر قواعد التحقق أو الميزانية):
  1) الدرس الأساسي وحده يحجز مجموعة التزامن الخاصة به؛ الإثراء (نطق الكلمات/أمثلتها) مستقل تمامًا ولا يمرّ من هنا.
  2) تشغيلات احتياطية كثيرة تخرج بصمت خلال ثوانٍ إذا اكتمل درس اليوم أو لم يحن وقت المحاولة التالية.
  3) محاولات الدرس محدودة يوميًا (MAX_ATTEMPTS) مع فاصل بين المحاولة والتي تليها (COOLDOWN_MIN): لا تكرار لانهائي ولا إغراق لـGemini.
  4) كل مرحلة ناجحة تُحفظ في المستودع فورًا (نص الدرس بعد التحقق، ثم الصوت كل بضعة ملفات)، فلا يُعاد توليد ما نجح ولا يُصرف رصيد مرتين.
  5) إن اكتمل الدرس ولم يصل الموقع المنشور (فشل نشر) يُعاد النشر فقط، دون أي توليد.
"""
from __future__ import annotations

import json
import os
import time
import subprocess
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import daily_lesson as dl  # noqa: E402

MAX_ATTEMPTS = 8          # محاولات توليد الدرس في اليوم الواحد (كل واحدة محدودة بميزانية زمنية)
COOLDOWN_MIN = 20         # أقل فاصل بين نهاية محاولة وبداية التي تليها
START_HOUR = 9            # لا محاولة مجدولة قبل 9:00 بتوقيت أوتاوا
LAST_HOUR = 23            # آخر وقت للمحاولات المجدولة (ينتهي اليوم عند منتصف الليل)
EARLY_WAIT_FROM = 5       # تشغيلة مجدولة بين 5:00 و9:00 أوتاوا تنتظر حتى 9:00 (جدولة GitHub تتأخر وتُسقط مواعيد؛ التشغيلات المبكرة ثابتة)
ALERT_HOUR = 23           # سياسة الهدوء: بلاغ واحد فقط في اليوم، عند الساعة 11:00 مساءً بتوقيت أوتاوا، إن بقي درس اليوم غير منشور
STATE_REL = "audio/daily-state.json"
PAGES_LATEST = "https://mahmoud486-a11y.github.io/almodhesh-audio/latest.json"


def state_path() -> Path:
    return dl.ROOT / STATE_REL


def load_state(path: Path | None = None) -> dict:
    data = dl.read_json(path or state_path(), {})
    return data if isinstance(data, dict) else {}


def day_state(state: dict, day: str) -> dict:
    return state.get(day) or {"attempts": 0, "last_start": "", "last_end": "", "outcome": ""}


def mark_start(day: str, now_utc: datetime | None = None, path: Path | None = None) -> dict:
    now = now_utc or datetime.now(timezone.utc)
    state = load_state(path)
    d = day_state(state, day)
    d["attempts"] = int(d.get("attempts", 0)) + 1
    d["last_start"] = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    d["outcome"] = "running"
    state = {k: v for k, v in state.items() if k >= (datetime.strptime(day, "%Y-%m-%d") - timedelta(days=14)).strftime("%Y-%m-%d")}
    state[day] = d
    dl.write_json(path or state_path(), state)
    return d


def mark_end(day: str, outcome: str, now_utc: datetime | None = None, path: Path | None = None) -> None:
    now = now_utc or datetime.now(timezone.utc)
    state = load_state(path)
    d = day_state(state, day)
    d["last_end"] = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    d["outcome"] = outcome
    state[day] = d
    dl.write_json(path or state_path(), state)


def lesson_published(day: str) -> bool:
    lesson = dl.read_json(dl.LESSONS_DIR / f"{day}.json", None)
    return bool(lesson) and not lesson.get("pending_audio")


def _parse(ts: str) -> datetime | None:
    try:
        return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def seconds_until_start(now_local: datetime) -> int:
    """ثواني الانتظار حتى 9:00 بتوقيت أوتاوا اليوم (0 إن فات الموعد أو كانت الساعة قبل 5:00: لا انتظار)."""
    if not (EARLY_WAIT_FROM <= now_local.hour < START_HOUR):
        return 0
    start = now_local.replace(hour=START_HOUR, minute=0, second=0, microsecond=0)
    return max(0, int((start - now_local).total_seconds()))


def decide(event: str, now_local: datetime, state: dict, published: bool, deployed_date: str | None,
           now_utc: datetime | None = None, archive_start: str = "") -> dict:
    """يقرّر: توليد (run) أو إعادة نشر فقط (redeploy) أو تخطٍّ صامت. يعتمد على ساعة أوتاوا الفعلية لا على موعد الـcron
    (جدولة GitHub قد تتأخر ساعات؛ وتشغيل متأخر بعد 9:00 ما زال مفيدًا)."""
    day = now_local.strftime("%Y-%m-%d")
    now_utc = now_utc or datetime.now(timezone.utc)
    out = {"run": False, "redeploy": False, "reason": "", "wait": 0}
    if archive_start and day < archive_start:
        out["reason"] = f"{day} قبل بداية الأرشيف {archive_start}: لا توليد ولا استهلاك رصيد (الموقع يعرض رسالة الانتظار الهادئة)."
        return out
    if published:
        if deployed_date is not None and deployed_date != day:
            out.update(redeploy=True, reason=f"درس {day} مكتمل لكن الموقع المنشور على {deployed_date}: إعادة نشر فقط، بلا توليد.")
        else:
            out["reason"] = f"درس {day} مكتمل ومنشور: لا عمل."
        return out
    if event != "schedule":
        out.update(run=True, reason="تشغيل يدوي.")
        return out
    if now_local.hour < START_HOUR:
        out["wait"] = seconds_until_start(now_local)
        out["reason"] = f"قبل 9:00 بتوقيت أوتاوا ({now_local.strftime('%H:%M')}): تخطٍّ."
        return out
    if now_local.hour > LAST_HOUR:
        out["reason"] = "متأخر جدًا لمحاولة مجدولة اليوم."
        return out
    d = day_state(state, day)
    if int(d.get("attempts", 0)) >= MAX_ATTEMPTS:
        out["reason"] = f"بلغت محاولات اليوم الحد ({MAX_ATTEMPTS}): لا مزيد حتى الغد (منعًا للتكرار اللانهائي)."
        return out
    last = _parse(d.get("last_end", "")) or _parse(d.get("last_start", ""))
    if last and d.get("outcome") != "running" and now_utc - last < timedelta(minutes=COOLDOWN_MIN):
        out["reason"] = f"آخر محاولة قبل أقل من {COOLDOWN_MIN} دقيقة: تخطٍّ صامت."
        return out
    if d.get("outcome") == "running" and last and now_utc - last < timedelta(minutes=30):
        out["reason"] = "محاولة أخرى قيد التشغيل: لا تداخل."
        return out
    out.update(run=True, reason=f"محاولة {int(d.get('attempts', 0)) + 1} من {MAX_ATTEMPTS}.")
    return out


def deployed_latest(opener=urllib.request.urlopen, url: str = PAGES_LATEST) -> str | None:
    try:
        data = json.load(opener(url + "?u=" + str(int(datetime.now().timestamp())), timeout=15))
        return str(data.get("lesson")) if isinstance(data, dict) else None
    except Exception:
        return None


def alert_day(now_local: datetime) -> str | None:
    """اليوم المطلوب فحصه للبلاغ اليومي الوحيد: 11 مساءً لليوم نفسه، أو بعد منتصف الليل (تأخر جدولة GitHub) لليوم السابق. وإلا لا شيء."""
    if now_local.hour == ALERT_HOUR:
        return now_local.strftime("%Y-%m-%d")
    if now_local.hour == 0:
        return (now_local - timedelta(days=1)).strftime("%Y-%m-%d")
    return None


def alert_needed(day: str, published: bool, deployed_date: str | None) -> bool:
    """لا بلاغ إلا إذا لم يُنشر درس اليوم فعلًا: غير مكتمل محليًا، أو منشور في المستودع لكن الموقع الحي ما زال على يوم آخر.
    (تعذّر قراءة الموقع الحي = مجهول: لا بلاغ كاذب.)"""
    if not published:
        return True
    return deployed_date is not None and deployed_date != day


def commit_push(message: str, paths: list[str], run=subprocess.run, retries: int = 3, sleep=None) -> bool:
    """نقطة حفظ: git add/commit/push. إن فشلت لا تُوقف العمل (تُحاوَل المرحلة التالية لاحقًا)."""
    import time
    sleep = sleep or time.sleep
    def git(*a):
        return run(["git", *a], capture_output=True, text=True, cwd=dl.ROOT)
    try:
        git("config", "user.name", "github-actions[bot]")
        git("config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com")
        git("add", "--", *paths)
        if git("diff", "--cached", "--quiet").returncode == 0:
            return True
        if git("commit", "-q", "-m", message + " [skip ci]").returncode != 0:
            return False
        for i in range(1, retries + 1):
            if git("pull", "--rebase", "-q").returncode == 0 and git("push", "-q").returncode == 0:
                return True
            git("rebase", "--abort")
            sleep(i * 5)
    except Exception:
        return False
    return False


def checkpoint_enabled() -> bool:
    return os.environ.get("CHECKPOINT_COMMIT") == "1"


def checkpoint(message: str, paths: list[str] | None = None, run=subprocess.run) -> bool:
    if not checkpoint_enabled():
        return False
    return commit_push(message, paths or ["site", "audio"], run=run)


def _sleep_until_start(seconds: int, sleeper=time.sleep) -> None:
    """ينام على دفعات (حدّ أقصى 4 ساعات وربع)؛ الدفعات تسمح بالإلغاء النظيف."""
    left = min(int(seconds), 4 * 3600 + 900) + 30
    while left > 0:
        step = min(left, 300)
        sleeper(step)
        left -= step


def main(argv: list[str]) -> int:
    """بوابة workflow: تكتب run/redeploy في GITHUB_OUTPUT وتطبع السبب."""
    event = os.environ.get("EVENT", "workflow_dispatch")
    now_local = dl.now_local()
    day = now_local.strftime("%Y-%m-%d")
    published = lesson_published(day)
    deployed = deployed_latest() if published else None
    try:
        astart = str(json.loads((Path(__file__).resolve().parent.parent / "config" / "archive.json").read_text(encoding="utf-8")).get("start", ""))
    except (OSError, ValueError):
        astart = ""
    res = decide(event, now_local, load_state(), published, deployed, archive_start=astart)
    if event == "schedule" and res.get("wait") and not res["run"]:
        # وصلت التشغيلة مبكرًا (قبل 9:00): ننتظر 9:00 أوتاوا ثم نقرّر من جديد بدل الخروج وفقدان اليوم إن أُسقطت مواعيد ما بعد 9:00.
        print(f"وصلت مبكرًا ({now_local.strftime('%H:%M')} أوتاوا): انتظار {res['wait'] // 60} دقيقة حتى 9:00 ثم إعادة القرار.", flush=True)
        _sleep_until_start(res["wait"])
        now_local = dl.now_local()
        day = now_local.strftime("%Y-%m-%d")
        published = lesson_published(day)
        deployed = deployed_latest() if published else None
        res = decide(event, now_local, load_state(), published, deployed, archive_start=astart)
    print(res["reason"])
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(f"run={'true' if res['run'] else 'false'}\nredeploy={'true' if res['redeploy'] else 'false'}\n")
    dl.summary(("▶️ " if res["run"] else "⏭ ") + res["reason"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
