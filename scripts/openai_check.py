"""فحص حي يدوي واحد وأدنى للمراجع النهائي (OpenAI): طلب صغير واحد بميزانية محجوزة وتكلفة فعلية مسجّلة في السجل الدائم.
يستخدم الدوال نفسها التي يستخدمها الإنتاج (حجز → إرسال → تسوية من usage). لا يكتب درسًا ولا صوتًا، والمفتاح من البيئة فقط ولا يُطبع."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import daily_lesson as dl  # noqa: E402
import openai_review as orv  # noqa: E402
import reliability as rel  # noqa: E402

SAMPLE = {
    "stories": [{
        "headline": "Talks end without deal on border crossings", "summary": "Negotiators said on Monday that talks ended without a deal, and that another round may be held next week.",
        "headline_ar": "انتهت المحادثات بدون صفقة حول المعابر", "summary_ar": "قال المفاوضون يوم الاثنين إن المحادثات انتهت بدون اتفاق وأنه قد تُعقد جولة ثانية الاسبوع القادم.",
        "topic_ar": "مفاوضات", "source_items": [{"title": "Talks end without deal on border crossings",
                                                "description": "Negotiators said on Monday that talks ended without a deal, and another round may be held next week."}]}],
    "words": [{"en": "negotiators", "ar": "متفاوضين", "example_en": "The negotiators met again.", "example_ar": "التقى المتفاوضين مجددا."}],
    "glossary": {"deal": "صفقة"}, "exercises": []}


def main() -> int:
    cfg = orv.config()
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not key:
        print("OPENAI_API_KEY غير متوفر في هذه التشغيلة (لم يُرسل شيء).")
        return 1
    day = dl.now_local().strftime("%Y-%m-%d")
    led = orv.load_ledger()
    body, user = orv.build_request(cfg, SAMPLE)
    digest = "check-" + orv.digest_of(SAMPLE) + "-" + day
    try:
        rid, worst = orv.reserve(led, cfg, day, digest, len(orv.SYSTEM) + len(user))
    except orv.Unavailable as e:
        print("لا طلب (ميزانية/قيد):", e)
        return 1
    orv.save_ledger(led)
    if not rel.checkpoint("OpenAI live check reservation", ["audio"]) and os.environ.get("CHECKPOINT_COMMIT") == "1":
        orv.release(led, rid)
        orv.save_ledger(led)
        print("تعذّر حفظ الحجز في المستودع: لا طلب.")
        return 1
    print(f"حُجز أسوأ مبلغ {worst:.5f}$ (نموذج {cfg['model']}, effort {cfg['reasoning_effort']}, max_output {cfg['max_output_tokens']}).")
    try:
        resp = orv.http_post(cfg, body, key)
    except orv.Definitive as e:
        orv.release(led, rid)
        led["last_error"] = str(e)[:200]
        orv.save_ledger(led)
        print("رفض قاطع من الخادم (لا فوترة):", e)
        return 2
    except Exception as e:  # noqa: BLE001
        orv.charge_unknown(led, rid, orv.sanitize(e, key))
        orv.save_ledger(led)
        print("انقطاع بعد الإرسال؛ احتُسبت أسوأ حالة:", orv.sanitize(e, key))
        return 2
    actual, used = orv.usage_cost(cfg, resp)
    orv.settle(led, rid, actual, {"status": "check", **used, "day": day})
    orv.save_ledger(led)
    print(f"النموذج المُرجَع: {resp.get('model')} | الحالة: {resp.get('status')} | المستوى: {used['tier']}")
    print(f"توكنات: مدخلات {used['input_tokens']} (مخزنة {used['cached_tokens']}) | مخرجات {used['output_tokens']} (منها تفكير {used['reasoning_tokens']})")
    print(f"الكلفة الفعلية: {actual:.6f}$ | الإجمالي التراكمي: {led['total_spent_usd']:.6f}$ | هذا الشهر: {led['months'].get(orv.month_of(day), 0):.6f}$")
    try:
        out, _ = orv.parse_response(resp)
        print("JSON صالح، عدد التصحيحات المقترحة:", len(out["corrections"]))
        for c in out["corrections"][:8]:
            ok = bool(orv.PATH_RE.match(str(c.get("path", ""))))
            print(" -", c.get("path"), "| مسار مقبول:" , ok, "|", str(c.get("reason", ""))[:60])
        print("المقترحات الخام:", json.dumps(out["corrections"], ensure_ascii=False)[:900])
    except ValueError as e:
        print("رد غير صالح:", e)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
