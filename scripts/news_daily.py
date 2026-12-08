"""الدرس اليومي الشخصي: خمسة أخبار من الجزيرة الإنجليزية (RSS الرسمي فقط) → Gemini (الطبقة المجانية) → تحقق → صوت ElevenLabs.

- المصدر الوحيد: https://www.aljazeera.com/xml/rss/all.xml (عناوين وأوصاف فقط؛ لا كشط ولا نص مقالات).
- لا يُكتب أي خبر لا يسنده عنوان/وصف العنصر المختار (تحقق آلي من الأسماء والأرقام)، وإلا يُرفض الدرس ولا يُنشر.
- Gemini: مفتاح مجاني بلا فوترة. لا بديل مدفوع: عند أي فشل (حصة، خطأ) تتوقف التشغيلة ويصلك بلاغ.
- لا Claude API.
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from html import unescape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import daily_lesson as dl  # noqa: E402
import news_lesson as nl  # noqa: E402

RSS_URL = "https://www.aljazeera.com/xml/rss/all.xml"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
MODELS = [m for m in os.environ.get("GEMINI_MODELS", "gemini-3.5-flash,gemini-3.1-flash-lite,gemini-3.5-flash-lite").split(",") if m.strip()]
SKIP_CATEGORIES = {"opinions", "sport", "features"}  # أخبار فقط (لا مقالات رأي ولا رياضة)
CAPITALS = re.compile(r"\b[A-Z][A-Za-z'’-]{2,}\b")
NUMBERS = re.compile(r"\d[\d,.]*")
MIN_EN, MAX_EN = 60, 200
ALLOWED_TITLES = {"president", "prime", "minister", "secretary", "secretary-general", "general", "donald"}  # ألقاب شائعة لا تُعدّ ادعاءً جديدًا


def fetch_rss(opener=urllib.request.urlopen) -> list[dict]:
    req = urllib.request.Request(RSS_URL, headers={"User-Agent": "almodhesh-personal-learning/1.0 (single daily read)"})
    root = ET.fromstring(opener(req, timeout=30).read())
    items = []
    for it in root.iter("item"):
        g = lambda t: unescape((it.findtext(t) or "").strip())  # noqa: E731
        link = g("link").split("?")[0]
        items.append({"title": g("title"), "desc": g("description"), "url": link, "pub": g("pubDate"),
                      "category": g("category"), "video": "/video/" in link})
    return items


def candidates(items: list[dict]) -> list[dict]:
    out = [i for i in items if i["category"].lower() not in SKIP_CATEGORIES and "breaking news story" not in i["desc"].lower()]
    return [{**i, "id": n} for n, i in enumerate(out, 1)]


def prompt(cands: list[dict], today: str) -> str:
    rows = "\n".join(f'{c["id"]}. [{"video" if c["video"] else "article"}] {c["title"]} — {c["desc"]}' for c in cands)
    return f"""You prepare a private English-learning lesson (CEFR B1–B2) from Al Jazeera English headlines of {today}.
CANDIDATES (title — one-sentence description; this is ALL the information you have):
{rows}

Choose FIVE different major international stories most likely to stay in this evening's TV news (prefer world politics, conflict, diplomacy, economy and major public-affairs stories; avoid minor events, duplicates, crime curiosities, science or sport features).
Write ONE natural English sentence per story ({MIN_EN}-{MAX_EN} characters, 15-26 words) using ONLY facts stated in that candidate's title/description.
NEVER add any name, number, place, date or claim that is not in that candidate's text. State the news fact itself (who did what), never vague summaries like 'experts suggest'. Keep authentic news vocabulary.
The Arabic must be grammatically correct Modern Standard Arabic, natural news style, faithful to the English.
Return JSON only:
{{"stories":[{{"news_id":int,"topic_ar":"short Arabic title","en":"...","ar":"accurate Modern Standard Arabic translation"}}x5],
 "words":[{{"en":"word exactly as it appears in the sentences, lowercase","ar":"Arabic meaning"}}x20 distinct useful nouns/verbs/adjectives, no function words],
 "glossary":{{"every distinct lowercase word of the 5 sentences (strip punctuation, keep apostrophes and hyphens)":"short Arabic meaning"}},
 "exercises":[{{"question":"English question","question_ar":"Arabic question","options":["4 distinct options"],"answer":0-3}}x3 testing the main idea or a detail of the sentences]}}"""


def call_gemini(text: str, api_key: str, opener=urllib.request.urlopen, models: list[str] | None = None) -> dict:
    body = json.dumps({"contents": [{"parts": [{"text": text}]}],
                       "generationConfig": {"responseMimeType": "application/json", "temperature": 0.3, "maxOutputTokens": 16000}}).encode()
    last = ""
    for model in (models or MODELS):
        req = urllib.request.Request(GEMINI_URL.format(model=model), data=body, method="POST",
                                     headers={"x-goog-api-key": api_key, "Content-Type": "application/json"})
        try:
            data = json.load(opener(req, timeout=120))
            return json.loads(data["candidates"][0]["content"]["parts"][0]["text"])
        except urllib.error.HTTPError as e:  # 429/404 على نموذج مجاني: جرّب التالي المجاني، ولا شيء مدفوع
            last = f"{model}: HTTP {e.code}"
        except (KeyError, IndexError, ValueError) as e:
            last = f"{model}: bad response {type(e).__name__}"
    raise nl.Stop(f"تعذّر الحصول على رد من Gemini المجاني ({last}). لا بديل مدفوعًا؛ لن يُنشر درس اليوم.")


def validate(data: dict, cands: list[dict]) -> list[str]:
    errs = []
    by_id = {c["id"]: c for c in cands}
    feed_text = " ".join(f'{c["title"]} {c["desc"]}' for c in cands).lower()  # أسماء عامة (مثل لقب الرئيس) ترد في الخلاصة نفسها
    stories = data.get("stories") or []
    if len(stories) != 5:
        return [f"need 5 stories, got {len(stories)}"]
    if len({s.get("news_id") for s in stories}) != 5:
        errs.append("stories must come from 5 different candidates")
    for n, s in enumerate(stories, 1):
        en, c = s.get("en", "").strip(), by_id.get(s.get("news_id"))
        if not c:
            errs.append(f"story {n}: unknown news_id")
            continue
        if not MIN_EN <= len(en) <= MAX_EN or dl.ARABIC.search(en):
            errs.append(f"story {n}: English length/script invalid")
        if not dl.ARABIC.search(s.get("ar", "")) or not s.get("topic_ar", "").strip():
            errs.append(f"story {n}: Arabic missing")
        source = f'{c["title"]} {c["desc"]}'
        low = source.lower()
        flat = source.replace(",", "")
        for num in NUMBERS.findall(en):
            n = num.rstrip(".,").replace(",", "")
            if n and n not in flat:
                errs.append(f"story {n}: number '{num}' not in source")
        for cap in (re.sub(r"['’]s$", "", c) for c in CAPITALS.findall(en)):
            if cap.lower() not in low and cap.lower().rstrip("s") not in feed_text and cap.lower() not in ALLOWED_TITLES and not en.startswith(cap):
                errs.append(f"story {n}: name '{cap}' not in the feed text")
    toks = {t for s in stories for t in dl.tokens(s.get("en", ""))}
    words = data.get("words") or []
    lowered = [w.get("en", "").strip().lower() for w in words]
    if len(words) != 20 or len(set(lowered)) != 20:
        errs.append("need exactly 20 distinct words")
    for w in words:
        if w.get("en", "").strip().lower() not in toks:
            errs.append(f"word '{w.get('en')}' not in sentences")
        if not dl.ARABIC.search(w.get("ar", "")):
            errs.append(f"word '{w.get('en')}' has no Arabic")
    gl = {k.lower() for k, v in (data.get("glossary") or {}).items() if dl.ARABIC.search(str(v))}
    missing = [t for t in toks if t not in gl]
    if len(missing) > max(2, len(toks) // 20):
        errs.append(f"glossary missing: {', '.join(sorted(missing)[:20])}")
    ex = data.get("exercises") or []
    if len(ex) != 3:
        errs.append("need 3 exercises")
    for n, e in enumerate(ex, 1):
        o = [x.strip() for x in e.get("options", []) if isinstance(x, str)]
        if len(o) != 4 or len({x.lower() for x in o}) != 4 or not isinstance(e.get("answer"), int) or not 0 <= e["answer"] <= 3:
            errs.append(f"exercise {n}: invalid options/answer")
        if dl.ARABIC.search(e.get("question", "")) or not dl.ARABIC.search(e.get("question_ar", "")):
            errs.append(f"exercise {n}: question language")
    return errs


def to_lesson(data: dict, cands: list[dict], day: datetime) -> dict:
    by_id = {c["id"]: c for c in cands}
    src = f"الجزيرة الإنجليزية · {dl.arabic_short_date(day)}"
    stories = []
    for s in data["stories"]:
        c = by_id[s["news_id"]]
        st = {"topic": s["topic_ar"].strip(), "en": s["en"].strip(), "ar": s["ar"].strip(), "source": src, "url": c["url"]}
        if c["video"]:
            st["video_url"] = c["url"]
        stories.append(st)
    view = {"stories": stories, "words": [[w["en"].strip().lower(), w["ar"].strip()] for w in data["words"]],
            "translations": {k.lower(): str(v) for k, v in data["glossary"].items()},
            "exercises": data["exercises"], "audio": {"stories": None, "words": None, "stories_ar": None},
            "generated_by": "gemini-free"}
    lesson = {"key": day.strftime("%Y-%m-%d"), "date": dl.arabic_long_date(day), "archive_date": dl.arabic_short_date(day),
              "archive_title": "أخبار الجزيرة الإنجليزية", "default_level": nl.LEVEL, "levels": {nl.LEVEL: view},
              "generated": {"by": "gemini-free", "source": "Al Jazeera English RSS titles and descriptions",
                            "at": datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")}, "pending_audio": True}
    for k in ("stories", "words", "translations", "exercises", "audio"):
        lesson[k] = view[k]
    return lesson


def run(api_key: str, rss=fetch_rss, gemini=call_gemini, now: datetime | None = None, attempts: int = 4) -> Path:
    nl.check_not_expired()
    if not api_key:
        raise nl.Stop("مفتاح GEMINI_API_KEY غير مضاف إلى أسرار المستودع (مفتاح مجاني من Google AI Studio بلا فوترة).")
    day = now or dl.now_local()
    path = dl.LESSONS_DIR / f"{day.strftime('%Y-%m-%d')}.json"
    if path.exists() and not dl.read_json(path, {}).get("pending_audio"):
        print(f"درس {path.stem} موجود ومكتمل.")
        return path
    cands = candidates(rss())
    if len(cands) < 8:
        raise nl.Stop(f"عدد أخبار RSS الصالحة قليل ({len(cands)}).")
    if not path.exists():
        errs: list[str] = []
        # الأفضل أولًا مع إعادة بملاحظات الرفض، ثم النماذج المجانية البديلة (كلها مجانية؛ لا شيء مدفوع)
        sequence = [MODELS[0], MODELS[0], *MODELS[1:]][:max(attempts, 1)]
        for model in sequence:
            text = prompt(cands, day.strftime("%A %d %B %Y"))
            if errs:
                text += "\n\nYour previous answer was rejected for: " + "; ".join(errs[:12]) + ". Fix these exactly."
            try:
                data = gemini(text, api_key, models=[model])
            except nl.Stop as e:  # نموذج غير متاح أو حصة منتهية: جرّب التالي
                errs = [str(e)]
                continue
            errs = validate(data, cands)
            if not errs:
                dl.write_json(path, to_lesson(data, cands, day))
                break
        else:
            raise nl.Stop("لم يجتز درس Gemini التحقق (لا يُنشر شيء لا يسنده المصدر): " + "; ".join(errs[:6]))
    return path


def main() -> int:
    try:
        path = run(os.environ.get("GEMINI_API_KEY", "").strip())
        ok = nl.generate_audio(path, os.environ.get("ELEVENLABS_API_KEY", "").strip())
    except nl.Expired as e:
        print(f"::notice title=انتهت المدة::{e}")
        dl.summary(f"⏹ {e}")
        return 0
    except nl.Stop as e:
        print(f"::error title=إيقاف آمن::{e}")
        nl.record_stop(str(e))
        dl.summary(f"⛔ {e}")
        return 2
    dl.summary("✅ درس اليوم جاهز" if ok else "⚠️ الصوت ناقص؛ لن يُنشر")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
