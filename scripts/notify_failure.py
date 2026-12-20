"""بلاغ فشل النشر (GitHub Issue) يصل بالبريد: يذكر المالك بـ @ ويُسنَد إليه، فيصله إشعار حتى لو لم يكن «مراقبًا» للمستودع.
وضع --test يفتح بلاغ اختبار مجانيًا (دون Claude أو ElevenLabs) للتأكد من وصول البريد قبل الاعتماد عليه.
التشغيل في GitHub Actions بالمتغيرات: GH_TOKEN, OWNER, RUN_URL, DAY. لا يطبع أسرارًا."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FAILURES = ROOT / "logs" / "validation-failures.json"


STOP_NOTE = ROOT / "logs" / "news-last-stop.txt"


def reasons_text(path: Path = FAILURES, last: int = 12) -> str:
    if STOP_NOTE.exists():  # درس الأخبار الشخصي: سبب الإيقاف الدقيق
        return "- " + STOP_NOTE.read_text(encoding="utf-8").strip()
    rows = json.loads(path.read_text(encoding="utf-8"))[-last:] if path.exists() else []
    lines = [f"- {r['date']} | {r['step']} | {r['model']} | محاولة {r['attempt']} | {r['kind']}: " + "; ".join(r["reasons"])[:300]
             for r in rows]
    return "\n".join(lines) or "لا أسباب مسجَّلة (راجع سجل التشغيلة)"


def build(day: str, owner: str, run_url: str, test: bool, reasons: str) -> tuple[str, str]:
    mention = f"@{owner}\n\n" if owner else ""
    if test:
        return (f"🔔 المدهش: اختبار الإشعار {day}",
                f"{mention}هذا بلاغ اختباري مجاني (لا استدعاءات مدفوعة). إن وصلك بالبريد فإشعارات الفشل ستصلك.\n\nالتشغيلة: {run_url}")
    return (f"⚠️ المدهش: لم يُنشر درس {day}",
            f"{mention}لم يُنشر درس اليوم، ويبقى آخر درس صالح منشورًا. لم يُنسخ نص بين المستويات.\n\n"
            f"التشغيلة: {run_url}\n\nآخر أسباب الرفض المسجَّلة:\n{reasons}")


def run_gh(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(["gh", *args], capture_output=True, text=True)


def notify(day: str, owner: str, run_url: str, test: bool, gh=run_gh, reasons: str | None = None) -> str:
    title, body = build(day, owner, run_url, test, reasons if reasons is not None else reasons_text())
    found = gh(["issue", "list", "--state", "open", "--search", f"in:title {title}", "--json", "number", "--jq", ".[0].number"])
    number = (found.stdout or "").strip()
    if number:
        gh(["issue", "comment", number, "--body", body])
        return f"comment #{number}"
    cmd = ["issue", "create", "--title", title, "--body", body]
    res = gh(cmd + (["--assignee", owner] if owner else []))
    if res.returncode != 0 and owner:  # الإسناد قد يفشل؛ الذكر بـ @ يكفي للإشعار
        res = gh(cmd)
    if res.returncode != 0:
        raise SystemExit(f"تعذر فتح البلاغ: {(res.stderr or '')[:300]}")
    return "created"


def _issue_exists(title: str, gh, state: str) -> bool:
    found = gh(["issue", "list", "--state", state, "--search", f"in:title {title}", "--json", "number", "--jq", ".[0].number"])
    return bool((found.stdout or "").strip())


def _create_issue(title: str, body: str, owner: str, gh) -> bool:
    cmd = ["issue", "create", "--title", title, "--body", body]
    res = gh(cmd + (["--assignee", owner] if owner else []))
    if res.returncode != 0 and owner:
        res = gh(cmd)
    return res.returncode == 0


def alert_critical(kind: str, detail: str, gh=run_gh, owner: str | None = None) -> str:
    """بلاغ فوري وحيد لخطر مالي أو أمني حقيقي. لا يتكرر: إن وُجد بلاغ مفتوح بالعنوان نفسه لا يُفتح غيره ولا يُعلَّق عليه (لا بريد إضافي).
    بلا GH_TOKEN (اختبارات محلية) لا يفعل شيئًا. لا يطبع أسرارًا: النص المُمرَّر رسالة حماية جاهزة لا قيمة مفتاح."""
    if not os.environ.get("GH_TOKEN"):
        return "no token: skipped"
    owner = os.environ.get("OWNER", "") if owner is None else owner
    title = f"🚨 المدهش: خطر {'مالي' if kind == 'financial' else 'أمني'} يحتاج انتباهك"
    if _issue_exists(title, gh, "open"):
        return "already open"
    mention = f"@{owner}\n\n" if owner else ""
    body = (f"{mention}تم إيقاف العمل تلقائيًا حمايةً لك (لا إنفاق ولا تغيير حدث).\n\n**السبب:** {detail[:400]}\n\n"
            "هذا البلاغ يُرسَل مرة واحدة فقط ولا يتكرر. تفاصيل التشغيلة في تبويب Actions.")
    return "created" if _create_issue(title, body, owner, gh) else "failed to create"


def daily_alert(now_local, state: dict, gh=run_gh, published=None, deployed=None, owner: str | None = None, run_url: str = "") -> str:
    """البلاغ اليومي الوحيد: 11:00 مساءً بتوقيت أوتاوا، فقط إن بقي درس اليوم غير منشور. مرة واحدة لليوم (لا تعليقات ولا تكرار)."""
    import reliability as rel
    day = rel.alert_day(now_local)
    if day is None:
        return "not alert time"
    pub = rel.lesson_published(day) if published is None else published
    dep = (rel.deployed_latest() if pub else None) if deployed is None else deployed
    if not rel.alert_needed(day, pub, dep):
        return "published: no alert"
    owner = os.environ.get("OWNER", "") if owner is None else owner
    title, body = build(day, owner, run_url, False, reasons_text())
    d = rel.day_state(state, day)
    body += f"\n\nمحاولات اليوم: {d.get('attempts', 0)} — آخر نتيجة: {d.get('outcome') or 'لا شيء'}."
    if _issue_exists(title, gh, "all"):
        return "already alerted today"
    return "created" if _create_issue(title, body, owner, gh) else "failed to create"


def resolve(day: str, run_url: str, gh=run_gh) -> str:
    """نجحت التشغيلة: يُغلق بلاغ الفشل المفتوح لهذا اليوم (إن وُجد) بتعليق."""
    title, _ = build(day, "", run_url, False, "")
    found = gh(["issue", "list", "--state", "open", "--search", f"in:title {title}", "--json", "number", "--jq", ".[0].number"])
    number = (found.stdout or "").strip()
    if not number:
        return "no open issue"
    gh(["issue", "close", number, "--comment", f"نُشر درس {day} بنجاح في تشغيلة لاحقة: {run_url}"])
    return f"closed #{number}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--resolve", action="store_true")
    ap.add_argument("--daily-alert", action="store_true", help="البلاغ اليومي الوحيد: 11:00 مساءً أوتاوا إن لم يُنشر درس اليوم")
    ap.add_argument("--critical", choices=["financial", "security"], help="بلاغ فوري لخطر مالي/أمني حقيقي")
    a = ap.parse_args()
    if a.critical:
        print(alert_critical(a.critical, os.environ.get("DETAIL", "")))
        return 0
    if a.daily_alert:
        import reliability as rel
        import daily_lesson as dl
        print(daily_alert(dl.now_local(), rel.load_state(), run_url=os.environ.get("RUN_URL", "")))
        return 0
    if a.resolve:
        print(resolve(os.environ.get("DAY", ""), os.environ.get("RUN_URL", "")))
        return 0
    print(notify(os.environ.get("DAY", ""), os.environ.get("OWNER", ""), os.environ.get("RUN_URL", ""), a.test))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
