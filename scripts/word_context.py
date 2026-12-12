"""معنى سياقي + جملة مثال + ترجمتها لكل كلمة يمكن اختيارها من نص كل خبر (للكلمات المضافة يدويًا إلى بطاقات الخبر).

المفتاح ليس الكلمة وحدها: (تاريخ الدرس، رقم الخبر، الكلمة كما تظهر في نصه). فالكلمة نفسها قد يكون لها معنى مختلف في خبر آخر.
القواعد (أي إخفاق = لا توليد، ولا يتأثر الدرس اليومي):
  1) Gemini المجاني فقط، وبحد أقصى طلبين HTTP إضافيين يوميًا (يُحفظ العدّاد في audio/word-context-usage.json ويشمل كل تشغيل لليوم).
  2) HTTP 429 (نفاد الحصة) = إيقاف فوري بلا إعادة محاولة ولا نموذج بديل؛ يُستكمل في يوم لاحق.
  3) الدرس أولًا: لا يعمل قبل اكتمال درس اليوم (يُشغَّل بعد «News daily lesson» لا قبله).
  4) كل عنصر يُتحقق منه (معنى عربي، مثال إنجليزي 6–14 كلمة يحتوي الكلمة، ترجمة عربية، ولا نسخ حرفي من نص الخبر)؛ غير الصالح يُترك للاحقًا.
  5) الأولوية: المفردات المفيدة ثم الأسماء ثم الشائعة (لا استبعاد نهائي)، والأحدث فالأقدم.
  6) لا صوت جديد: النطق يبقى من تسجيلات ElevenLabs الموجودة. المفتاح في أسرار GitHub Actions فقط.
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import daily_lesson as dl  # noqa: E402
import generate_audio as tts  # noqa: E402
import news_daily as nd  # noqa: E402
import news_lesson as nl  # noqa: E402
import word_audio as wa  # noqa: E402

DAILY_REQUESTS = 2
BATCH = 130                       # عناصر في الطلب الواحد (الإخراج المتوقع ≈ 70 رمزًا للعنصر)
MIN_WORDS, MAX_WORDS = 6, 14
OUT_REL = "word-context.json"
USAGE_REL = "audio/word-context-usage.json"
ARABIC = dl.ARABIC


class QuotaStop(nl.Stop):
    """HTTP 429: توقّف فوري، ويُستكمل غدًا."""


def out_path() -> Path:
    return dl.SITE / OUT_REL


def usage_path() -> Path:
    return dl.ROOT / USAGE_REL


def story_blob(story: dict) -> str:
    return " ".join(t for t in wa.story_text(story) if t).strip()


def items_for(lessons: list[tuple[str, dict]]) -> list[dict]:
    """كل (درس، خبر، كلمة-كما-تظهر) فريد، مع مجموعة الأولوية العامة للكلمة."""
    found = wa.collect(lessons)
    out, order = [], 0
    for date, d in lessons:
        for si, story in enumerate(wa.view_of(d).get("stories") or []):
            seen = set()
            for text in wa.story_text(story):
                for tok in wa.selectable(text):
                    key = wa.norm(tok)
                    if key in seen:
                        continue
                    seen.add(key)
                    base = wa.base_of(key)
                    group = wa.group_of(base, found[base]) if base in found else 0
                    out.append({"date": date, "story": si, "key": key, "word": tok, "group": group, "order": order})
                    order += 1
    return out


def load_store() -> dict:
    data = dl.read_json(out_path(), None)
    return data if isinstance(data, dict) and isinstance(data.get("lessons"), dict) else {"version": 1, "lessons": {}}


def have(store: dict, it: dict) -> bool:
    return it["key"] in (store["lessons"].get(it["date"], {}).get(str(it["story"]), {}))


def pending(lessons, store) -> list[dict]:
    todo = [i for i in items_for(lessons) if not have(store, i)]
    todo.sort(key=lambda i: (i["group"], -int(i["date"].replace("-", "")), i["story"], i["order"]))
    return todo


def contains_word(example: str, key: str) -> bool:
    toks = re.findall(r"[a-zà-ÿ]+(?:[-'][a-zà-ÿ]+)*", example.lower().replace("’", "'"))
    base = re.sub(r"'s$", "", key)
    forms = {base + s for s in ("", "s", "es", "d", "ed", "ing", "ly", "er", "ers")}
    if base.endswith("s") and len(base) > 3:
        forms.add(base[:-1])
    if base.endswith("y") and len(base) > 3:
        forms |= {base[:-1] + "ies", base[:-1] + "ied"}
    if base.endswith("e"):
        forms |= {base[:-1] + "ing"}
    return any(t in forms or re.sub(r"'s$", "", t) in forms for t in toks)


def item_errors(entry: dict, key: str, story_text: str) -> list[str]:
    m, e, a = (str(entry.get(k, "")).strip() for k in ("m", "e", "a"))
    errs = []
    if not ARABIC.search(m) or len(m) > 60:
        errs.append("meaning needs a short Arabic gloss")
    if ARABIC.search(e) or not MIN_WORDS <= len(e.split()) <= MAX_WORDS:
        errs.append(f"example must be {MIN_WORDS}-{MAX_WORDS} English words")
    elif not contains_word(e, key):
        errs.append("example must contain the word")
    elif e.lower().rstrip(".!?") in story_text.lower():
        errs.append("example copies the source text")
    if not ARABIC.search(a):
        errs.append("example needs an Arabic translation")
    return errs


def build_prompt(batch: list[dict], texts: dict[tuple, str]) -> str:
    stories, rows = {}, []
    for n, it in enumerate(batch, 1):
        sid = f"{it['date']}#{it['story'] + 1}"
        stories.setdefault(sid, texts[(it["date"], it["story"])])
        rows.append(f"{n} | {sid} | {it['word']}")
    ctx = "\n".join(f"[{sid}] {t}" for sid, t in stories.items())
    return f"""You build vocabulary flashcards for an Arabic-speaking B1-B2 learner of American English who reads news stories.
STORIES (the only context; each word below appears in the story named in its row):
{ctx}

ROWS ("n | story | word"):
{chr(10).join(rows)}

For EVERY row give:
- m: the SHORT Arabic meaning of the word AS USED IN THAT STORY (a real gloss, 1-4 words; for a proper name give the Arabic form of the name, adding what it is only if the story says so).
- e: ONE natural, commonly used American English example sentence, {MIN_WORDS}-{MAX_WORDS} words, that contains the word (exact form or a simple inflection) and uses it in the SAME meaning as in the story.
- a: an accurate natural Modern Standard Arabic translation of e.
{nd.EXAMPLE_STYLE}
The example must be an everyday, generic sentence: do NOT repeat or paraphrase the story and do NOT state or imply any news fact, number, quote or claim about real people, places or events (never invent facts). A proper name may appear in a harmless generic sentence.
Do not skip rows. Return JSON only: {{"items":[{{"n":1,"m":"...","e":"...","a":"..."}}]}}"""


def call_once(prompt_text: str, api_key: str, model: str, opener=urllib.request.urlopen) -> dict:
    """طلب HTTP واحد فقط: بلا إعادة محاولة. 429 → QuotaStop."""
    body = json.dumps({"contents": [{"parts": [{"text": prompt_text}]}],
                       "generationConfig": {"responseMimeType": "application/json", "temperature": 0.3, "maxOutputTokens": 32000}}).encode()
    req = urllib.request.Request(nd.GEMINI_URL.format(model=model), data=body, method="POST",
                                 headers={"x-goog-api-key": api_key, "Content-Type": "application/json"})
    try:
        data = json.load(opener(req, timeout=240))
        return json.loads(data["candidates"][0]["content"]["parts"][0]["text"])
    except urllib.error.HTTPError as e:
        if e.code == 429:
            raise QuotaStop("نفدت حصة Gemini المجانية (HTTP 429): توقّف فوري؛ يُستكمل في يوم لاحق.") from None
        raise nl.Stop(f"{model}: HTTP {e.code}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise nl.Stop(f"{model}: {type(e).__name__}") from None
    except (KeyError, IndexError, ValueError) as e:
        raise nl.Stop(f"{model}: bad response {type(e).__name__}") from None


def run(api_key: str, today: str | None = None, gemini=None, dry_run: bool = False) -> dict:
    nl.check_not_expired()
    today = today or tts.local_date(dl.TIMEZONE)
    lessons = wa.personal_lessons()
    store = load_store()
    todo = pending(lessons, store)
    usage = dl.read_json(usage_path(), {})
    used = int(usage.get(today, 0))
    res = {"requests": 0, "used_today": used, "added": 0, "pending": len(todo), "skipped": "", "stopped": ""}
    today_lesson = dl.read_json(dl.LESSONS_DIR / f"{today}.json", None)
    if not today_lesson or today_lesson.get("pending_audio"):
        res["skipped"] = "درس اليوم غير مكتمل: لا طلبات للكلمات (الدرس أولًا)."
    elif not todo:
        res["skipped"] = "لا كلمات متبقية."
    elif dry_run:
        res["skipped"] = "dry-run"
    elif not api_key:
        raise nl.Stop("لا يوجد مفتاح Gemini.")
    else:
        texts = {(d, si): story_blob(s) for d, l in lessons for si, s in enumerate(wa.view_of(l).get("stories") or [])}
        gemini = gemini or call_once
        failures = 0
        while used < DAILY_REQUESTS and todo:
            batch = todo[:BATCH]
            model = nd.MODELS[min(failures, len(nd.MODELS) - 1)]
            used += 1                                           # يُحسب قبل الإرسال، ويُحفظ فورًا (حتى لو تعطّل ما بعده)
            usage[today] = used
            dl.write_json(usage_path(), usage)
            res["requests"] += 1
            try:
                data = gemini(build_prompt(batch, texts), api_key, model)
            except QuotaStop as e:
                res["stopped"] = str(e)
                break
            except nl.Stop as e:
                failures += 1
                res["stopped"] = str(e)
                continue
            by = {r.get("n"): r for r in (data.get("items") or []) if isinstance(r, dict)}
            ok = 0
            for n, it in enumerate(batch, 1):
                r = by.get(n)
                if not r or item_errors(r, it["key"], texts[(it["date"], it["story"])]):
                    continue
                slot = store["lessons"].setdefault(it["date"], {}).setdefault(str(it["story"]), {})
                slot[it["key"]] = {"m": r["m"].strip(), "e": r["e"].strip(), "a": r["a"].strip()}
                ok += 1
            res["added"] += ok
            if ok:
                dl.write_json(out_path(), store)
            todo = pending(lessons, store)
            if not ok:
                failures += 1
                res["stopped"] = "الرد لم يحتوِ عناصر صالحة."
            else:
                res["stopped"] = ""
        res["pending"] = len(todo)
        res["used_today"] = used
    res["coverage"] = coverage(lessons, store)
    return res


def coverage(lessons, store) -> dict:
    rows = {}
    for date, d in lessons:
        its = [i for i in items_for([(date, d)])]
        miss = [i for i in its if not have(store, i)]
        rows[date] = {"items": len(its), "covered": len(its) - len(miss), "missing": sorted({i["key"] for i in miss})}
    return rows


def summary_lines(res: dict) -> list[str]:
    lines = [f"طلبات Gemini اليوم: {res['used_today']}/{DAILY_REQUESTS} (هذا التشغيل {res['requests']})؛ أُضيف {res['added']} عنصرًا؛ المتبقي {res['pending']}."]
    for k in ("skipped", "stopped"):
        if res.get(k):
            lines.append(res[k])
    for date, r in res["coverage"].items():
        lines.append(f"{date}: {r['covered']}/{r['items']} كلمة-خبر لها معنى ومثال")
    return lines


def main(argv: list[str]) -> int:
    dry = "--dry-run" in argv or "--report" in argv
    try:
        res = run(os.environ.get("GEMINI_API_KEY", "").strip(), dry_run=dry)
    except nl.Expired as e:
        print(f"::notice title=انتهت المدة::{e}")
        return 0
    except nl.Stop as e:                      # خطوة اختيارية: لا تُفشل التشغيل ولا تفتح بلاغًا
        print(f"::notice title=أمثلة الكلمات: إيقاف آمن::{e}")
        dl.summary(f"⛔ أمثلة الكلمات: {e}")
        return 0
    for line in summary_lines(res):
        print(line)
    dl.summary("\n".join("- " + x for x in summary_lines(res)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
