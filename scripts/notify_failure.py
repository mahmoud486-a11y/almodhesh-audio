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
    ap.add_argument("--if-persistent", action="store_true", help="بلاغ فقط عند استمرار العطل (3 محاولات فاشلة أو تأخر الدرس بعد 11:00)")
    a = ap.parse_args()
    if a.if_persistent:
        import reliability as rel
        import daily_lesson as dl
        now = dl.now_local()
        if not rel.issue_needed(now.strftime("%Y-%m-%d"), now, rel.load_state(), rel.lesson_published(now.strftime("%Y-%m-%d"))):
            print("فشل مؤقت: ستُعاد المحاولة تلقائيًا؛ لا بلاغ بعد.")
            return 0
    if a.resolve:
        print(resolve(os.environ.get("DAY", ""), os.environ.get("RUN_URL", "")))
        return 0
    print(notify(os.environ.get("DAY", ""), os.environ.get("OWNER", ""), os.environ.get("RUN_URL", ""), a.test))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
