"""فحص أمني خفيف مجاني: هل ظهر مفتاح API حقيقي في أي ملف متتبَّع في المستودع (العام)؟ المفاتيح مكانها أسرار Actions فقط.
يطبع أسماء الملفات فقط (لا قيمة المفتاح). عند الاكتشاف يفتح بلاغًا أمنيًا فوريًا واحدًا (scripts/notify_failure.py --critical security)."""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATTERNS = [re.compile(p) for p in (r"AIza[0-9A-Za-z_\-]{35}", r"\bsk_[0-9a-f]{40,}\b", r"sk-ant-[0-9A-Za-z_\-]{20,}", r"\bsk-(?:proj-)?[0-9A-Za-z_\-]{32,}", r"\bgs" r"k_[0-9A-Za-z]{30,}", r"xi-api-key['\"]?\s*[:=]\s*['\"][0-9a-f]{32,}")]
SKIP_PREFIX = ("tests/", "backups/")


def scan(root: Path = ROOT, files: list[str] | None = None) -> list[str]:
    if files is None:
        out = subprocess.run(["git", "ls-files"], cwd=root, capture_output=True, text=True).stdout
        files = [f for f in out.splitlines() if not f.startswith(SKIP_PREFIX) and not f.endswith((".mp3", ".png", ".jpg", ".ico", ".woff2"))]
    hits = []
    for f in files:
        try:
            text = (root / f).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if any(p.search(text) for p in PATTERNS):
            hits.append(f)
    return hits


def main() -> int:
    hits = scan()
    if not hits:
        print("فحص الأسرار: نظيف.")
        return 0
    print("::error title=أمني::يبدو أن مفتاحًا ظاهر في الملفات: " + ", ".join(hits))
    import os
    os.environ.setdefault("DETAIL", "يبدو أن مفتاح API ظاهر في ملفات المستودع العام: " + ", ".join(hits[:5]) + ". أدِر المفتاح (rotate) فورًا من لوحة المزوّد.")
    import notify_failure as nf
    print(nf.alert_critical("security", os.environ["DETAIL"]))
    return 1


if __name__ == "__main__":
    sys.exit(main())
