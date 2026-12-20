"""فحص يدوي (workflow_dispatch) لمزوّد Groq المجاني: المفتاح، النماذج، الجودة على RSS حقيقي، الحدود، الإخفاق الاحتياطي، واستئناف الأجزاء.
لا يكتب درسًا ولا يلمس الموقع ولا ElevenLabs ولا Gemini (لا مفتاح لهما هنا). كل الكتابة في مجلد مؤقت. لا يطبع المفتاح أبدًا."""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_site_data as bsd  # noqa: E402
import daily_lesson as dl  # noqa: E402
import lesson_parts as lp  # noqa: E402
import news_daily as nd  # noqa: E402
import news_lesson as nl  # noqa: E402

KEY = os.environ.get("GROQ_API_KEY", "").strip()
SKIP = re.compile(r"whisper|tts|guard|playai|embed|orpheus|compound|safeguard|vision-preview|allam", re.I)
PREFER = ["gpt-oss-120b", "qwen", "llama-3.3-70b", "kimi", "gpt-oss-20b", "llama-4", "llama"]
OUT: list[str] = []


def say(*a):
    line = " ".join(str(x) for x in a)
    line = line.replace(KEY, "***") if KEY else line
    print(line, flush=True)
    OUT.append(line)


def http(url: str):
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {KEY}", "User-Agent": "almodhesh-personal-learning/1.0"})
    return urllib.request.urlopen(req, timeout=30)


def list_models() -> list[str]:
    with http("https://api.groq.com/openai/v1/models") as r:
        data = json.load(r)
    return sorted(m["id"] for m in data["data"] if m.get("active", True))


def pick(ids: list[str]) -> list[str]:
    forced = [m for m in os.environ.get("CHECK_MODELS", "").split(",") if m.strip()]
    if forced:
        return forced
    ok = [m for m in ids if not SKIP.search(m)]
    ranked = []
    for pref in PREFER:
        for m in ok:
            if pref in m and m not in ranked:
                ranked.append(m)
    return ranked[:4]


class Meter:
    """يلفّ urlopen: يعدّ الطلبات الفعلية ويلتقط ترويسات حدود المعدل (لا المفتاح)."""
    def __init__(self):
        self.requests, self.headers, self.parts = 0, {}, []

    def __call__(self, req, timeout):
        self.requests += 1
        try:
            m = re.search(r"\[\[PART:([\w:]+)\]\]", json.loads(req.data)["messages"][-1]["content"])
            self.parts.append(m.group(1) if m else "other")
        except Exception:
            self.parts.append("?")
        r = urllib.request.urlopen(req, timeout=timeout)
        self.headers = {k.lower(): v for k, v in r.headers.items() if k.lower().startswith(("x-ratelimit", "retry-after"))}
        return r


def dead(code):
    def f(text, key, **kw):
        raise nl.Stop(code)
    return f


def run_lesson(model: str, cands, budget: int, dictionary: dict, fail_after: int | None = None, draft=None):
    meter = Meter()
    n = {"c": 0}

    def groq(text, key, **kw):
        if fail_after is not None and n["c"] >= fail_after:
            raise nl.Stop("simulated Groq outage")
        n["c"] += 1
        return lp.call_groq(text, key, opener=meter, models=[model], day="check", pace=lp.GROQ_PACE)

    chain = lp.Chain(dead("HTTP 429"), "x", groq=groq, groq_key=KEY, groq_models=[model], models=["g-primary"])
    draft = draft if draft is not None else lp.load_draft("check")
    draft.setdefault("cands", cands)
    t = time.time()
    try:
        data = lp.build_parts(draft, chain, cands, "Saturday 19 December 2026", nd.story_count(), False, budget, dictionary)
        errs = nd.validate(data, cands, budget, False)
        return data, errs, meter, chain, time.time() - t, draft
    except nl.Stop as e:
        return None, [str(e)[:300]], meter, chain, time.time() - t, draft


def main() -> int:
    if not KEY:
        say("❌ GROQ_API_KEY غير موجود في أسرار المستودع (أو فارغ).")
        return 1
    say("✔ المفتاح موجود (لا يُطبع). التحقق من صلاحيته بقراءة قائمة النماذج...")
    try:
        ids = list_models()
    except urllib.error.HTTPError as e:
        say(f"❌ المفتاح مرفوض أو الخدمة لا تستجيب: HTTP {e.code}")
        return 1
    say(f"✔ المفتاح يعمل. النماذج النشطة ({len(ids)}): " + ", ".join(ids))
    tmp = Path(tempfile.mkdtemp())
    dl.ROOT = tmp  # كل ما يُكتب (المسودات، سجل الاستخدام) في مجلد مؤقت
    lp.GROQ_DAILY_MAX = 200
    dictionary = {}
    try:
        dictionary = bsd.merged_translations(bsd.load_lessons(Path("site/lessons")))
    except Exception:
        pass
    cands = nd.candidates(nd.fetch_rss())
    say(f"RSS الحقيقي: {len(cands)} خبرًا مرشحًا.")
    budget = 4000
    models = pick(ids)
    say("النماذج المختبَرة:", models)
    results = {}
    for m in models:
        say(f"\n===== {m} =====")
        lp.drafts_dir = lambda m=m: tmp / f"drafts-{m.replace('/', '_')}"
        data, errs, meter, chain, secs, draft = run_lesson(m, cands, budget, dictionary)
        results[m] = {"ok": data is not None and not errs, "errors": errs, "requests": meter.requests, "secs": round(secs)}
        say(("✅ اجتاز كل الفحوص الإنتاجية" if results[m]["ok"] else "⛔ لم يجتز: " + "; ".join(errs)[:600]),
            f"| طلبات: {meter.requests} | {round(secs)} ث")
        say("ترويسات الحدود (آخر طلب):", json.dumps(meter.headers))
        say("سجل السلسلة:", " || ".join(chain.history[-8:])[:700])
        if data:
            for s in data["stories"][:5]:
                say("  EN:", s["headline"], "|", s["summary"])
                say("  AR:", s["headline_ar"], "|", s["summary_ar"])
            for w in data["words"][:5]:
                say("  WORD:", w["en"], "=", w["ar"], "|", w["example_en"], "|", w["example_ar"])
    good = [m for m, r in results.items() if r["ok"]]
    say("\n===== الخلاصة =====")
    say(json.dumps(results, ensure_ascii=False))
    if not good:
        say("لا نموذج اجتاز. لا يُنصح بتفعيل Groq كمزوّد احتياطي بهذه النماذج.")
        summary(OUT)
        return 2
    best = min(good, key=lambda m: (results[m]["requests"], results[m]["secs"]))
    say("الأفضل (أقل طلبات/وقت مع اجتياز كل الفحوص):", best)

    # --- التحويل التلقائي: Gemini يفشل بأشكال مختلفة، وGroq يكمل الجزء
    say("\n===== اختبار التحويل التلقائي (جزء واحد لكل حالة) =====")
    sel = [[1], [2], [3], [4], [5]]
    by_id = {c["id"]: c for c in cands}
    ids1 = [c["id"] for c in cands[:1]]
    cap = max(200, int((budget - 450) / 5))
    cases = {"429": dead("HTTP 429"), "503": dead("HTTP 503"), "timeout": dead("TimeoutError"),
             "invalid": lambda text, key, **kw: {"stories": []}}
    for name, g in cases.items():
        meter = Meter()
        chain = lp.Chain(g, "x", groq=lambda text, key, **kw: lp.call_groq(text, key, opener=meter, models=[best], day="check", pace=lp.GROQ_PACE),
                         groq_key=KEY, groq_models=[best], models=["g-primary"])
        try:
            chain.ask(lp.story_prompt(1, ids1, by_id, False, cap), lambda d: lp.check_story(1, d, ids1, cands, by_id, False, cap))
            say(f"✅ Gemini={name}: أكمل Groq الجزء ({meter.requests} طلب Groq)")
        except nl.Stop as e:
            say(f"⛔ Gemini={name}: لم يكتمل: {e}"[:300])

    # --- استئناف بلا استهلاك مكرر: انقطاع Groq بعد 4 طلبات ثم استئناف
    say("\n===== اختبار نقطة الحفظ والاستئناف =====")
    lp.drafts_dir = lambda: tmp / "drafts-resume"
    draft = lp.load_draft("resume")
    _, e1, m1, _, _, draft = run_lesson(best, cands, budget, dictionary, fail_after=4, draft=draft)
    saved = sorted(draft.get("stories", {}).keys()) + [k for k in ("words", "exercises") if k in draft] + (["selection"] if "selection" in draft else [])
    say("بعد الانقطاع المحاكى: طلبات", m1.requests, "الأجزاء المحفوظة:", saved)
    _, e2, m2, _, _, _ = run_lesson(best, cands, budget, dictionary, draft=draft)
    dup = set(m1.parts) & set(m2.parts) - {"glossary"}
    say("بعد الاستئناف: ", "اجتاز" if not e2 else "لم يجتز " + "; ".join(e2)[:300], "| طلبات الاستئناف:", m2.requests, "| أجزاء أُعيدت:", sorted(dup) or "لا شيء")
    say("\nالفوترة: لا يمكن التحقق منها عبر الـAPI؛ راجع console.groq.com ← Settings ← Billing (يجب أن تكون الخطة Free بلا بطاقة).")
    summary(OUT)
    return 0


def summary(lines):
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a", encoding="utf-8") as f:
            f.write("```\n" + "\n".join(lines)[:60000] + "\n```\n")


if __name__ == "__main__":
    sys.exit(main())
