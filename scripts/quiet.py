"""بوابة الخطوات الاختيارية (كلمات الصوت/السياق/الأمثلة): تعمل فقط بعد أن يكتمل درس اليوم فعلًا (أو يدويًا).
السبب: تشغيلة الدرس اليومية تنتهي الآن «ناجحة تقنيًا» حتى حين لا تكتمل المحاولة (لا بريد فشل)، فلا يكفي حدث نجاحها لإطلاق الإثراء."""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import daily_lesson as dl  # noqa: E402
import reliability as rel  # noqa: E402


def ready(event: str, now_local=None) -> bool:
    if event == "workflow_dispatch":
        return True
    day = (now_local or dl.now_local()).strftime("%Y-%m-%d")
    return rel.lesson_published(day)


def main() -> int:
    ok = ready(os.environ.get("EVENT", "workflow_dispatch"))
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(f"ready={'true' if ok else 'false'}\n")
    dl.summary("▶️ درس اليوم مكتمل: يعمل الإثراء." if ok else "⏭ درس اليوم غير مكتمل: لا إثراء الآن (لا خطأ).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
