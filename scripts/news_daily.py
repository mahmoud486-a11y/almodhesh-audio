"""الدرس اليومي الشخصي: خمسة أخبار (قابلة للضبط: stories في config/news_activation.json) من الجزيرة الإنجليزية (RSS الرسمي فقط) → Gemini (الطبقة المجانية) → تحقق → صوت ElevenLabs.

- المصدر الوحيد: https://www.aljazeera.com/xml/rss/all.xml (عناوين وأوصاف فقط؛ لا كشط ولا نص مقالات).
- لا يُكتب أي خبر لا يسنده عنوان/وصف العنصر المختار (تحقق آلي من الأسماء والأرقام)، وإلا يُرفض الدرس ولا يُنشر.
- Gemini: مفتاح مجاني بلا فوترة. لا بديل مدفوع: عند أي فشل (حصة، خطأ) تتوقف التشغيلة ويصلك بلاغ.
- لا Claude API.
"""
from __future__ import annotations

import copy
import json
import time
import os
import re
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from html import unescape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_site_data as bsd  # noqa: E402
import daily_lesson as dl  # noqa: E402
import news_lesson as nl  # noqa: E402

RSS_URL = "https://www.aljazeera.com/xml/rss/all.xml"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
MODELS = [m for m in os.environ.get("GEMINI_MODELS", "gemini-3.5-flash,gemini-3.1-flash-lite,gemini-3.5-flash-lite").split(",") if m.strip()]
SKIP_CATEGORIES = {"opinions", "sport", "features"}  # أخبار فقط (لا مقالات رأي ولا رياضة)
CAPITALS = re.compile(r"\b[A-Z][A-Za-z'’-]{2,}\b")
NUMBERS = re.compile(r"\d[\d,.]*")
def story_count() -> int:
    return int(nl.settings().get("stories", 2))


MIN_EN, MAX_EN = 60, 520
MIN_BUDGET = 2400  # أقل حصة يومية تكفي ست أخبار بجملة ملخص واحدة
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


BREAKING_NOTE = "breaking news story"
STOPWORDS = set("""that this with from have has had will would could should been were are was and for the but not you your they their there about after before over under into than then them these those what when where which while who whom whose also more most some such only just very said says say new its his her our out off all any can may might must per via amid against between during within without across toward towards still back""".split())
# أسماء الدول والصفات الجنسية والألقاب العامة لا تكفي وحدها لاعتبار خبرين «الحدث نفسه» (تطوران منفصلان في البلد نفسه).
GENERIC = set("""israel israeli israelis gaza palestinian palestinians palestine russia russian russians ukraine ukrainian ukrainians china chinese united states american americans iran iranian iranians syria syrian lebanon lebanese yemen yemeni sudan sudanese india indian pakistan pakistani turkey turkish europe european africa african asia asian britain british france french german germany japan japanese korea korean north south cuba cuban venezuela venezuelan taiwan taiwanese egypt egyptian saudi arabia arab arabs middle east west western president prime minister government leader leaders official officials military forces army troops people killed kills killing dead death deaths attack attacks strike strikes war talks says amid police court trump biden putin netanyahu""".split())


def info_tokens(c: dict) -> set[str]:
    words = re.findall(r"[A-Za-z][A-Za-z'’-]{3,}|\d[\d,.]{2,}", f'{c["title"]} {c["desc"]}'.lower())
    return {w.strip("'’-,.") for w in words if w not in STOPWORDS and w not in GENERIC and len(w.strip("'’-,.")) >= 4}


def same_event(a: dict, b: dict, strict: bool = False) -> bool:
    """هل عنصرا RSS عن الحدث نفسه؟ تشابه الكلمات المميِّزة (بلا الدول والألقاب العامة): تطوران منفصلان في البلد نفسه لا يُدمجان.
    strict=True للرفض (لا يُرفض اختيار إلا عند تطابق قوي)، وغير strict لتلميح «تقارير متعلقة» للنموذج."""
    ta, tb = info_tokens(a), info_tokens(b)
    shared = len(ta & tb)
    if not ta or not tb:
        return False
    jac = shared / len(ta | tb)
    return (shared >= 4 or (shared >= 3 and jac >= 0.4)) if strict else (shared >= 3 or (shared >= 2 and jac >= 0.3))


def clusters(cands: list[dict], strict: bool = False) -> dict[int, int]:
    """معرّف المرشح ← رقم مجموعة الحدث (اتحاد-بحث بسيط)."""
    parent = {c["id"]: c["id"] for c in cands}
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for i, a in enumerate(cands):
        for b in cands[i + 1:]:
            if same_event(a, b, strict):
                parent[find(a["id"])] = find(b["id"])
    return {c["id"]: find(c["id"]) for c in cands}


def strip_breaking(desc: str) -> str:
    return " ".join(x for x in re.split(r"(?<=[.!?])\s+", desc) if BREAKING_NOTE not in x.lower()).strip()


def candidates(items: list[dict]) -> list[dict]:
    """المرشحون: أخبار فقط (لا رأي/رياضة/تقارير خاصة). عناصر «breaking news story» تُبقى عند توفر حقائق كافية (وصف غير فارغ بعد حذف
    الجملة الآلية، أو عنوان وافٍ) فلا يغيب حدث كبير لأنه بلا فيديو أو بعنصر واحد؛ وإلا تُحذف لأن لا حقائق للملخص."""
    out = []
    for i in items:
        if i["category"].lower() in SKIP_CATEGORIES:
            continue
        if BREAKING_NOTE in i["desc"].lower():
            desc = strip_breaking(i["desc"])
            if len(desc) < 40 and len(i["title"].split()) < 9:
                continue
            i = {**i, "desc": desc, "breaking": True}
        out.append(i)
    out = [{**i, "id": n} for n, i in enumerate(out, 1)]
    groups = clusters(out)
    sizes: dict[int, int] = {}
    for g in groups.values():
        sizes[g] = sizes.get(g, 0) + 1
    return [{**c, "related": sizes[groups[c["id"]]] - 1} for c in out]


def candidate_rows(cands: list[dict]) -> str:
    """سطر لكل مرشح: العلامات مؤشرات داعمة فقط (breaking / تقارير متعلقة / فيديو)، لا ترتّب الأهمية بنفسها."""
    def tags(c):
        t = ["video" if c.get("video") else "article"]
        if c.get("breaking"):
            t.append("breaking")
        if c.get("related"):
            t.append(f'{c["related"]} related report(s)')
        return ", ".join(t)
    return "\n".join(f'{c["id"]}. [{tags(c)}] {c["title"]} — {c["desc"]}' for c in cands)


def selection_rules(count: int) -> str:
    n = WORDS.get(count, str(count)).lower()
    return f"""Choose the {n} most significant global news events of the day, from ALL the candidates below (do not favour the newest entries). Apply this hierarchy, in order:
1. Global importance and international consequences: this is the absolute priority and outweighs everything below.
2. Major breaking developments and ongoing international events (a [breaking] tag marks one).
3. Editorial prominence and the likelihood of continued coverage through the day and evening.
4. Repeated reporting about the same event ("N related reports"): a supporting indicator only.
5. A [video] item: a secondary indicator only. A major event must NOT be skipped because it has no video or only one entry, and a video must never outweigh importance.
The {n} stories must be {n} genuinely DIFFERENT events: never two reports or angles of the same event. Two separate developments in the same country are different events only if they are really different developments. Apply no category or region quotas and no preference for any topic beyond importance. You only see the RSS, so never claim a story was shown on any TV programme."""


WORDS = {2: "TWO", 3: "THREE", 4: "FOUR", 5: "FIVE", 6: "SIX", 7: "SEVEN"}


EXAMPLE_STYLE = ("Example sentences: natural, idiomatic AMERICAN English that a native speaker would really say, 6-14 words, B1-B2 level, "
                 "memorable and useful in real conversation. Use the word's most common collocation, in the same sense it has in the story. "
                 "For everyday words use a practical daily-life situation (work, home, travel, shopping, health). For political, economic or "
                 "specialized words use a natural generic news-style sentence WITHOUT real names, dates or real current events. "
                 "NEVER childish, artificial, forced or odd (no 'in their game', no animals fighting, no sentences about toys or kids' play). "
                 "The Arabic translation must be accurate, natural Modern Standard Arabic of that exact sentence.")


ARABIC_STYLE = ("ARABIC TRANSLATION QUALITY (top priority): write professional, natural Modern Standard Arabic in the style of a good Arabic news desk "
                "(الفصحى الإخبارية). Translate the MEANING in context, not word by word, and avoid calques and awkward literal phrasing. Keep every fact, "
                "name, number and political nuance exactly: keep attribution and hedging (said/claimed/alleged/accused/reportedly → قال/زعم/ادّعى/اتهم/بحسب), "
                "never soften or sharpen a claim, never add or drop information. Write numerals as digits exactly as in the English. Use the established "
                "Arabic spelling of well-known names and places (e.g. نتنياهو، غزة، الأمم المتحدة، الولايات المتحدة), and standard Arabic news terms for titles and "
                "institutions. Use only Arabic script (no English, Chinese or other-script words) except well-known acronyms that appear in the English text.")


def prompt(cands: list[dict], today: str, budget: int, original_headlines: bool, count: int | None = None) -> str:
    count = count or story_count()
    n_words, n_stories = WORDS.get(count, str(count)), WORDS.get(count, str(count)).lower()
    rows = candidate_rows(cands)
    headline_rule = ("\"headline\" must be the candidate title copied EXACTLY, character for character." if original_headlines else
                     "\"headline\": write your OWN short neutral English headline (4-12 words) in your own words, in sentence case (only the first word and proper names capitalized); do NOT copy the candidate title.")
    return f"""You prepare a private English-learning lesson (CEFR B1–B2) from Al Jazeera English headlines of {today}.
CANDIDATES (title — one-sentence description; this is ALL the information you have):
{rows}

{selection_rules(count)}
For each story give "news_ids": 1-3 candidate ids about the SAME event (the first is the main one).
{headline_rule}
EXAMPLES rule — {EXAMPLE_STYLE}
"summary": write TWO clear B1–B2 sentences (one only if the sources hold too little) using ONLY facts stated in the chosen candidates' titles/descriptions. Write every name EXACTLY in the form it appears in the candidates: do NOT expand abbreviations (e.g. Fed, EU, UN, US), do NOT turn a country into a demonym or the reverse (Korea/Korean), and do NOT shorten or lengthen a name. NEVER add any name (not even a first name or a title), number, place, date or claim not in them. No filler, no vague phrases like 'experts suggest'.
{ARABIC_STYLE}
BUDGET: the total characters of (headline + summary) in English plus (headline_ar + summary_ar) in Arabic, summed over the {n_stories} stories, plus the 20 words, must be at most {budget}. Shorter is fine.
Return JSON only:
{{"stories":[{{"news_ids":[int],"headline":"...","headline_ar":"Arabic translation of the headline","summary":"...","summary_ar":"Arabic translation of the summary","topic_ar":"very short Arabic label"}}x{count}],
 "words":[{{"en":"word exactly as it appears in the headlines/summaries, lowercase","ar":"Arabic meaning","example_en":"one natural example sentence that uses this exact word (see EXAMPLES rule)","example_ar":"its accurate Arabic translation"}}x20 distinct useful nouns/verbs/adjectives, no function words],
 "glossary":{{"every distinct lowercase word of the {n_stories} headline+summary texts (strip punctuation, keep apostrophes and hyphens)":"short Arabic meaning"}},
 "exercises":[{{"question":"English question","question_ar":"Arabic question","options":["4 distinct options"],"answer":0-3}}x3 testing the main idea or a detail]}}"""


def spoken(headline: str, summary: str) -> str:
    h = headline.strip()
    return (h if h[-1:] in ".!?" else h + ".") + " " + summary.strip()


def spoken_ar(headline_ar: str, summary_ar: str) -> str:
    h = headline_ar.strip()
    return (h if h[-1:] in ".!?؟" else h + ".") + " " + summary_ar.strip()


def review_prompt(data: dict, cands: list[dict]) -> str:
    by_id = {c["id"]: c for c in cands}
    rows = []
    for n, st in enumerate(data["stories"], 1):
        src = " | ".join(f'{by_id[i]["title"]} — {by_id[i]["desc"]}' for i in st["news_ids"])
        rows.append(f'{n}. SOURCE: {src}\n   EN headline: {st["headline"]}\n   EN summary: {st["summary"]}\n'
                    f'   AR headline: {st["headline_ar"]}\n   AR summary: {st["summary_ar"]}')
    words = "; ".join(f'{w["en"]}={w["ar"]} | "{w["example_en"]}" = "{w["example_ar"]}"' for w in data["words"])
    return f"""REVIEW TASK. You are a strict bilingual (English/Arabic) news editor and a professional Arabic copy editor. {ARABIC_STYLE} For each numbered story check:
(a) every claim in the English headline and summary is supported by the SOURCE text (nothing invented, no wrong meaning);
(b) the Arabic is faithful to the English (no omission, addition or distortion) and is natural, grammatical Modern Standard Arabic news style.
Also check the Arabic meaning of each vocabulary word and the faithful, natural Arabic of its example sentence: {words}
Fix the Arabic only when needed (keep it faithful). Do NOT change the English headlines or summaries.\nAlso judge each example sentence against this rule: {EXAMPLE_STYLE}\nIf an example is awkward, unnatural, childish, forced or in the wrong sense, give a better one in \"examples_en\" (it must contain the exact word) AND its Arabic in \"examples_ar\". Leave good examples out.
{chr(10).join(rows)}
Return JSON only: {{"stories":[{{"n":int,"unsupported":true|false,"headline_ar":"final Arabic headline","summary_ar":"final Arabic summary","issue":"short note or empty"}}x(one per story)],"words_ar":{{"english word":"corrected Arabic meaning (only the ones you changed)"}},"examples_en":{{"english word":"better English example (only the ones you changed)"}},"examples_ar":{{"english word":"Arabic example sentence (corrected or matching the new English; only the ones you changed)"}}}}"""


def apply_review(data: dict, rev: dict) -> tuple[list[str], dict]:
    """يطبّق تصحيحات العربية (إن احتوت عربية) ويعيد (أخطاء دلالية في الإنجليزية، ملخص المراجعة)."""
    errs, issues, fixed = [], [], 0
    by_n = {r.get("n"): r for r in (rev.get("stories") or []) if isinstance(r, dict)}
    for n, st in enumerate(data["stories"], 1):
        r = by_n.get(n)
        if not r:
            continue
        if r.get("unsupported") is True:
            errs.append(f"story {n}: reviewer says the English contains claims not supported by the source ({str(r.get('issue', ''))[:120]})")
        for key in ("headline_ar", "summary_ar"):
            new = str(r.get(key, "")).strip()
            if new and dl.ARABIC.search(new) and new != st[key]:
                st[key] = new
                fixed += 1
        if r.get("issue"):
            issues.append(f"{n}: {str(r['issue'])[:160]}")
    for w in data["words"]:
        new_en = str((rev.get("examples_en") or {}).get(w["en"], "")).strip()
        new_ar = str((rev.get("examples_ar") or {}).get(w["en"], "")).strip()
        if new_en and new_en != w["example_en"]:
            if not example_errors({"en": w["en"], "example_en": new_en, "example_ar": new_ar}):  # يحوي الكلمة، قصيرة، وبترجمة عربية معها
                w["example_en"], w["example_ar"] = new_en, new_ar
                fixed += 1
            else:
                issues.append(f"example for '{w['en']}' not replaced (invalid)")
        for field, key in (("ar", "words_ar"), ("example_ar", "examples_ar")):
            new = str((rev.get(key) or {}).get(w["en"], "")).strip()
            if new and dl.ARABIC.search(new) and new != w[field]:
                w[field] = new
                fixed += 1
    return errs, {"corrections": fixed, "issues": issues[:12]}


TRANSIENT = {500, 502, 503, 504}  # أعطال مؤقتة في الطبقة المجانية: تُعاد المحاولة بتمهّل قصير ثم ننتقل لنموذج آخر
RETRY_WAITS = (10, 25)   # ثوانٍ؛ المحاولات الطويلة تُوزَّع على تشغيلات لاحقة بدل الانتظار داخل تشغيلة واحدة
HTTP_TIMEOUT = 100       # ثانية لكل طلب (كان 240: مهلة واحدة تستهلك أربع دقائق)
TIME_BUDGET = 540        # ميزانية Gemini لكل تشغيلة (ثوانٍ): بعدها نتوقف ونترك المحاولة للتشغيلة التالية (تمنع تشغيلات 19 دقيقة)


def call_gemini(text: str, api_key: str, opener=urllib.request.urlopen, models: list[str] | None = None,
                sleep=time.sleep, waits=RETRY_WAITS, deadline: float | None = None, clock=time.monotonic) -> dict:
    """رد Gemini المجاني. 429 = حصة هذا النموذج منتهية: لا انتظار ولا إعادة على النموذج نفسه (ننتقل للتالي فورًا)؛
    5xx = إعادة بتمهّل قصير؛ مهلة/استجابة مشوّهة = النموذج التالي؛ وكل ذلك داخل ميزانية زمنية للتشغيلة."""
    body = json.dumps({"contents": [{"parts": [{"text": text}]}],
                       "generationConfig": {"responseMimeType": "application/json", "temperature": 0.3, "maxOutputTokens": 16000}}).encode()
    reasons: list[str] = []
    for model in (models or MODELS):
        for attempt in range(len(waits) + 1):
            if deadline is not None and clock() >= deadline:
                reasons.append("انتهت الميزانية الزمنية للتشغيلة")
                raise nl.Stop(f"تعذّر الحصول على رد من Gemini المجاني ({'; '.join(reasons)[-300:]}). ستُعاد المحاولة تلقائيًا في تشغيلة لاحقة؛ لا بديل مدفوعًا.")
            req = urllib.request.Request(GEMINI_URL.format(model=model), data=body, method="POST",
                                         headers={"x-goog-api-key": api_key, "Content-Type": "application/json"})
            try:
                data = json.load(opener(req, timeout=HTTP_TIMEOUT))
                return json.loads(data["candidates"][0]["content"]["parts"][0]["text"])
            except urllib.error.HTTPError as e:  # 404/400: لا فائدة من الإعادة؛ 5xx: إعادة بتمهّل؛ 429: النموذج التالي فورًا
                reasons.append(f"{model}: HTTP {e.code}")
                if e.code in TRANSIENT and attempt < len(waits):
                    sleep(waits[attempt])
                    continue
            except (urllib.error.URLError, TimeoutError, OSError) as e:  # مهلة/انقطاع: النموذج التالي
                reasons.append(f"{model}: {type(e).__name__}")
            except (KeyError, IndexError, ValueError, TypeError) as e:
                reasons.append(f"{model}: bad response {type(e).__name__}")
            break
    raise nl.Stop(f"تعذّر الحصول على رد من Gemini المجاني ({'; '.join(reasons)[-300:]}). ستُعاد المحاولة تلقائيًا في تشغيلة لاحقة؛ لا بديل مدفوعًا.")


def sentences(text: str) -> int:
    return len([x for x in re.split(r"(?<=[.!?])\s+", text.strip()) if x])


FOREIGN_SCRIPT = re.compile(r"[぀-ヿ㐀-鿿Ѐ-ӿ가-힯]")   # كتابة صينية/يابانية/روسية/كورية تتسرّب أحيانًا من النماذج


def arabic_issue(ar: str, en: str = "") -> str:
    """فحص آلي للترجمة العربية (لا يحكم على الأسلوب): حروف غريبة، إنجليزية متروكة، أرقام ناقصة. يعيد وصف المشكلة أو ''."""
    if FOREIGN_SCRIPT.search(ar):
        return "Arabic text contains non-Arabic script"
    letters = re.findall(r"[A-Za-z؀-ۿ]", ar)
    if letters and sum(c.isascii() for c in letters) / len(letters) > 0.25:
        return "Arabic text mostly Latin letters"
    allowed = {t.lower() for t in re.findall(r"[A-Za-z]+", en)}
    stray = [w for w in re.findall(r"[A-Za-z]{3,}", ar) if w.lower() not in allowed and not w.isupper()]
    if stray:
        return "English words left untranslated in Arabic: " + ", ".join(stray[:4])
    if en:
        dig = str.maketrans("٠١٢٣٤٥٦٧٨٩٫", "0123456789.")
        have = ar.translate(dig).replace(",", "").replace("٬", "")
        for num in re.findall(r"\d[\d,]*(?:\.\d+)?", en):
            k = num.rstrip(",").replace(",", "")
            if k and k not in have:
                return f"number {k} from the English is missing in the Arabic"
    return ""


WORD_TOKEN = re.compile(r"[a-zà-ÿ]+(?:[-'][a-zà-ÿ]+)*")


def occurs(word: str, text: str) -> bool:
    """مطابقة الكلمة لنص الخبر بالقاعدة نفسها التي تعرض بها الواجهة بطاقات الخبر (site/story-cards.js occurs)."""
    w = re.sub(r"['’]s$", "", word.lower().replace("’", "'").replace("‘", "'")).strip()
    if not w:
        return False
    norm = text.lower().replace("’", "'").replace("‘", "'")
    norm = re.sub(r"'s\b", "", norm)
    base = WORD_TOKEN.findall(norm)
    if " " in w:
        return f" {' '.join(WORD_TOKEN.findall(w))} " in f" {' '.join(base)} "
    toks = set()
    for t in base:
        toks.add(t)
        if "-" in t:
            toks.update(x for x in t.split("-") if x)
    forms = {w + x for x in ("", "s", "es", "d", "ed", "ing", "ly", "er", "ers")}
    if w.endswith("s") and len(w) > 3:
        forms.add(w[:-1])
    if w.endswith("y") and len(w) > 3:
        forms |= {w[:-1] + "ies", w[:-1] + "ied"}
    if w.endswith("e"):
        forms |= {w[:-1] + "ing", w + "d"}
    return bool(toks & forms)


def min_words_per_story(count: int) -> int:
    return {1: 10, 2: 7, 3: 4}.get(count, 0)


def distribution_errors(words: list, story_texts: list[str]) -> list[str]:
    """كلمات الدرس مأخوذة من الأخبار كلها: لكل خبر حدٌّ أدنى (7 من كل خبر عند خبرين) حتى تكون بطاقات كل خبر مفيدة."""
    need = min_words_per_story(len(story_texts))
    errs = []
    for n, text in enumerate(story_texts, 1):
        have = sum(1 for w in words if isinstance(w, dict) and occurs(str(w.get("en", "")), text))
        if have < need:
            errs.append(f"story {n} has only {have} of the 20 words; take at least {need} from every story")
    return errs


def example_errors(w: dict) -> list[str]:
    """جملة المثال: بسيطة، تحتوي الكلمة نفسها، إنجليزية، ولها ترجمة عربية."""
    en, ex, ar = w.get("en", "").strip().lower(), w.get("example_en", "").strip(), w.get("example_ar", "")
    if not ex or en not in ex.lower() or dl.ARABIC.search(ex) or not 4 <= len(ex.split()) <= 14:
        return [f"word '{w.get('en')}': needs a short English example sentence containing the word"]
    return [] if dl.ARABIC.search(ar) else [f"word '{w.get('en')}': example needs an Arabic translation"]


def story_errors(n: int, s: dict, by_id: dict, feed_text: str, original_headlines: bool) -> tuple[list[str], tuple[str, str] | None]:
    """فحص قصة واحدة (نفس قواعد validate بالضبط): يعيد (الأخطاء، (نص الإنجليزية، نص العربية)) والنص None إن كانت المصادر غير صالحة."""
    errs: list[str] = []
    ids = s.get("news_ids") or []
    srcs = [by_id.get(i) for i in ids]
    if not ids or len(ids) > 3 or not all(srcs):
        errs.append(f"story {n}: invalid news_ids")
        return errs, None
    head, summ = s.get("headline", "").strip(), s.get("summary", "").strip()
    if original_headlines:
        if head != srcs[0]["title"]:
            errs.append(f"story {n}: headline must be the exact RSS title")
    else:
        norm = lambda t: re.sub(r"\W+", " ", t).strip().lower()  # noqa: E731
        if not 2 <= len(head.split()) <= 14 or norm(head) in {norm(c["title"]) for c in srcs}:
            errs.append(f"story {n}: write your own short headline (not the RSS title)")
        if sum(w[:1].isupper() for w in head.split()) > max(2, len(head.split()) // 2):
            errs.append(f"story {n}: headline must be in sentence case (not Title Case)")
    if not summ or not 1 <= sentences(summ) <= 2:
        errs.append(f"story {n}: summary must be 1-2 sentences")
    en = spoken(head or "x", summ or "x")
    if not MIN_EN <= len(en) <= MAX_EN or dl.ARABIC.search(en):
        errs.append(f"story {n}: English length/script invalid")
    if not dl.ARABIC.search(s.get("headline_ar", "")) or not dl.ARABIC.search(s.get("summary_ar", "")) or not s.get("topic_ar", "").strip():
        errs.append(f"story {n}: Arabic missing")
    for field, en_field in (("headline_ar", "headline"), ("summary_ar", "summary")):
        issue = arabic_issue(s.get(field, ""), s.get(en_field, ""))
        if issue:
            errs.append(f"story {n}: {field}: {issue}")
    source = " ".join(f'{c["title"]} {c["desc"]}' for c in srcs)
    low, flat = source.lower(), source.replace(",", "")
    body = summ if original_headlines else f"{head}. {summ}"  # العنوان الأصلي مصدر بنفسه
    for num in NUMBERS.findall(body):
        k = num.rstrip(".,").replace(",", "")
        if k and k not in flat:
            errs.append(f"story {n}: number '{num}' not in source")
    for m in CAPITALS.finditer(body):
        cap = re.sub(r"['’]s$", "", m.group())
        initial = m.start() == 0 or re.search(r"[.!?]\s+$", body[:m.start()])  # أول كلمة في الجملة تُكتب بحرف كبير دائمًا
        if initial or cap.lower() in low or cap.lower().rstrip("s") in feed_text or cap.lower() in ALLOWED_TITLES:
            continue
        errs.append(f"story {n}: name '{cap}' not in the feed text")
    return errs, (en, spoken_ar(s.get("headline_ar", ""), s.get("summary_ar", "")))



def validate(data: dict, cands: list[dict], budget: int | None = None, original_headlines: bool = False, count: int | None = None) -> list[str]:
    count = count or story_count()
    errs = []
    by_id = {c["id"]: c for c in cands}
    feed_text = " ".join(f'{c["title"]} {c["desc"]}' for c in cands).lower()  # أسماء عامة (مثل لقب الرئيس) ترد في الخلاصة نفسها
    stories = data.get("stories") or []
    if len(stories) != count:
        return [f"need {count} stories, got {len(stories)}"]
    primaries = [(s.get("news_ids") or [None])[0] for s in stories]
    all_ids = [i for s in stories for i in (s.get("news_ids") or [])]
    if len(set(primaries)) != count or len(all_ids) != len(set(all_ids)):
        errs.append("stories must come from different candidates (no id repeated)")
    texts = []
    for n, s in enumerate(stories, 1):
        e, pair = story_errors(n, s, by_id, feed_text, original_headlines)
        errs += e
        if pair:
            texts.append(pair)
    toks = {t for en, _ in texts for t in dl.tokens(en)}
    words = data.get("words") or []
    lowered = [w.get("en", "").strip().lower() for w in words]
    if len(words) != 20 or len(set(lowered)) != 20:
        errs.append("need exactly 20 distinct words")
    story_texts = [en for en, _ in texts]
    for w in words:
        if w.get("en", "").strip().lower() not in toks:
            errs.append(f"word '{w.get('en')}' not in the texts")
        elif not any(occurs(w["en"], t) for t in story_texts):
            errs.append(f"word '{w.get('en')}' would not appear on any story's flashcards (use the plain form that occurs in the text)")
        if not dl.ARABIC.search(w.get("ar", "")):
            errs.append(f"word '{w.get('en')}' has no Arabic")
        for field in ("ar", "example_ar"):
            if FOREIGN_SCRIPT.search(str(w.get(field, ""))):
                errs.append(f"word '{w.get('en')}': {field} contains non-Arabic script")
        errs += example_errors(w)
    errs += distribution_errors(words, story_texts)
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
    if budget is not None:
        chars = sum(len(en) + len(ar) for en, ar in texts) + sum(len(w.get("en", "")) for w in words)
        if chars > budget:
            errs.append(f"total audio characters {chars} exceed the budget {budget}; shorten the summaries")
    return errs


def to_lesson(data: dict, cands: list[dict], day: datetime) -> dict:
    by_id = {c["id"]: c for c in cands}
    src = f"الجزيرة الإنجليزية · {dl.arabic_short_date(day)}"
    stories = []
    for s in data["stories"]:
        srcs = [by_id[i] for i in s["news_ids"]]
        main = srcs[0]
        st = {"topic": s["topic_ar"].strip(), "en": spoken(s["headline"], s["summary"]), "ar": spoken_ar(s["headline_ar"], s["summary_ar"]),
              "headline": s["headline"].strip(), "headline_ar": s["headline_ar"].strip(),
              "summary": s["summary"].strip(), "summary_ar": s["summary_ar"].strip(), "source": src,
              "url": next((c["url"] for c in srcs if not c["video"]), main["url"])}
        video = next((c["url"] for c in srcs if c["video"]), None)
        if video:
            st["video_url"] = video
        stories.append(st)
    view = {"stories": stories, "words": [[w["en"].strip().lower(), w["ar"].strip(), w["example_en"].strip(), w["example_ar"].strip()] for w in data["words"]],
            "translations": {k.lower(): str(v) for k, v in data["glossary"].items()},
            "exercises": data["exercises"], "audio": {"stories": None, "words": None, "stories_ar": None},
            "generated_by": "gemini-free"}
    lesson = {"key": day.strftime("%Y-%m-%d"), "date": dl.arabic_long_date(day), "archive_date": dl.arabic_short_date(day),
              "archive_title": "أخبار الجزيرة الإنجليزية", "default_level": nl.LEVEL, "levels": {nl.LEVEL: view},
              "generated": {"by": "gemini-free", "source": "Al Jazeera English RSS titles and descriptions",
                            "selection": {"basis": "official RSS + video indicators", "programme_coverage": "unverified"},
                            "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")},
              "review": data.get("_review", {"status": "skipped"}), "pending_audio": True}
    for k in ("stories", "words", "translations", "exercises", "audio"):
        lesson[k] = view[k]
    return lesson


def fetch_subscription(api_key: str) -> dict:
    import generate_audio as tts
    return json.loads(tts.api_request("GET", "/user/subscription", api_key, timeout=30))


def run(api_key: str, rss=fetch_rss, gemini=call_gemini, now: datetime | None = None, attempts: int = 5,
        subscription=None, eleven_key: str | None = None, budget_seconds: float = TIME_BUDGET, clock=time.monotonic,
        groq=None, groq_key: str | None = None) -> Path:
    nl.check_not_expired()
    if not api_key:
        raise nl.Stop("مفتاح GEMINI_API_KEY غير مضاف إلى أسرار المستودع (مفتاح مجاني من Google AI Studio بلا فوترة).")
    day = now or dl.now_local()
    path = dl.LESSONS_DIR / f"{day.strftime('%Y-%m-%d')}.json"
    if path.exists() and not dl.read_json(path, {}).get("pending_audio"):
        print(f"درس {path.stem} موجود ومكتمل.")
        return path
    if not path.exists():
        cfg = nl.settings()
        ek = eleven_key if eleven_key is not None else os.environ.get("ELEVENLABS_API_KEY", "").strip()
        info = subscription() if subscription else (fetch_subscription(ek) if ek else None)
        if not info:
            raise nl.Stop("تعذّر قراءة اشتراك ElevenLabs لحساب الميزانية؛ لا يُكتب درس.")
        nl.check_subscription(info, 0)  # يتأكد أن الدفع الزائد معطّل قبل أي عمل
        budget = min(nl.allowance(info), nl.DAILY_CAP)
        if budget < MIN_BUDGET:
            raise nl.Stop(f"الحصة اليومية الديناميكية ({budget}) أقل من الحد الأدنى للدرس ({MIN_BUDGET}).")
        import lesson_parts as lp
        day_s = day.strftime("%Y-%m-%d")
        draft = lp.load_draft(day_s)
        lp.prune_drafts(day_s)
        if draft.get("cands"):          # استئناف: نفس لقطة الأخبار التي بُنيت عليها الأجزاء المحفوظة (ثبات المعرّفات، ولا حاجة لـRSS)
            cands = draft["cands"]
        else:
            cands = candidates(rss())
            if len(cands) < 12:
                raise nl.Stop(f"عدد أخبار RSS الصالحة قليل ({len(cands)}).")
            draft["cands"] = cands
            lp.save_draft(draft)
        original = bool(cfg["original_headlines"])
        deadline = clock() + budget_seconds
        real = gemini is call_gemini
        gkey = groq_key if groq_key is not None else os.environ.get("GROQ_API_KEY", "").strip()
        chain = lp.Chain(gemini, api_key, groq=groq or (lp.call_groq if gkey else None), groq_key=gkey, deadline=deadline, clock=clock, pass_deadline=real)
        try:
            dictionary = bsd.merged_translations(bsd.load_lessons(dl.LESSONS_DIR, allow_empty=True))
        except ValueError:
            dictionary = {}
        try:
            data = lp.build_parts(draft, chain, cands, day.strftime("%A %d %B %Y"), story_count(), original, budget, dictionary)
        except nl.Stop as e:
            raise nl.Stop(f"{e} (الأجزاء المكتملة محفوظة وستُستأنف تلقائيًا)") from None
        errs = validate(data, cands, budget, original)
        if errs:                         # الفحص الكامل النهائي (بلا تخفيف): تُحذف الأجزاء المتهمة فقط
            lp.invalidate(draft, errs)
            raise nl.Stop("لم يجتز الدرس المجمَّع التحقق النهائي: " + "; ".join(errs)[:400] + " (تُعاد الأجزاء المتهمة فقط)")
        # مراجعة جودة الترجمة العربية والدقة الدلالية بـGemini المجاني (اختيارية: إن تعذّرت يُنشر الدرس ويُسجَّل ذلك)
        snapshot = copy.deepcopy(data)
        review, history = {"status": "skipped"}, list(chain.history)
        for rmodel in MODELS:
            if clock() >= deadline:
                history.append("review skipped: time budget")
                break
            try:
                rev = gemini(review_prompt(data, cands), api_key, models=[rmodel], **({"deadline": deadline} if real else {}))
            except nl.Stop as e:
                history.append(f"review {rmodel}: {e}"[:160])
                continue
            sem, review = apply_review(data, rev)
            review.update({"status": "done", "model": rmodel})
            if sem:
                lp.invalidate(draft, sem)
                raise nl.Stop("المراجعة وجدت ادعاءً غير مسنود: " + "; ".join(sem)[:300] + " (يُعاد الخبر المتهم فقط)")
            if validate(data, cands, budget, original):  # التصحيح كسر قيدًا (مثل الميزانية): نتجاهله
                data, review = snapshot, {"status": "done", "model": rmodel, "corrections": 0, "issues": ["corrections discarded"]}
            break
        if review.get("status") == "skipped" and chain.groq and chain.groq_key and clock() < deadline:
            # كل نماذج Gemini للمراجعة تعذّرت: نجرّب Groq المجاني (ضمن سقفه اليومي) حتى لا تُنشر الترجمة بلا مراجعة بلا داعٍ
            try:
                rev = chain.groq(review_prompt(data, cands), chain.groq_key, models=[lp.GROQ_MODELS[0]], day=day_s)
                sem, review = apply_review(data, rev)
                review.update({"status": "done", "model": "groq:" + lp.GROQ_MODELS[0]})
                if sem:
                    lp.invalidate(draft, sem)
                    raise nl.Stop("المراجعة وجدت ادعاءً غير مسنود: " + "; ".join(sem)[:300] + " (يُعاد الخبر المتهم فقط)")
                if validate(data, cands, budget, original):
                    data, review = snapshot, {"status": "done", "model": "groq", "corrections": 0, "issues": ["corrections discarded"]}
            except nl.Stop as e:
                if "غير مسنود" in str(e):
                    raise
                history.append(f"review groq: {e}"[:160])
        # المراجع النهائي (OpenAI) للدرس كاملًا قبل الصوت والنشر؛ أي فشل/سقف ⇒ يبقى الدرس كما راجعه Gemini/Groq بلا انقطاع
        import openai_review as orv
        import reliability as rel
        data, orep = orv.review(data, cands, day_s, lambda d: validate(d, cands, budget, original), draft, lp.save_draft,
                                lambda msg: rel.checkpoint(msg, ["audio"]))
        review["openai"] = orv.public_summary(orep)
        print("مراجعة OpenAI:", json.dumps(review["openai"], ensure_ascii=False), flush=True)
        fails = [h[:140] for h in history if not h.endswith(": ok")]
        print("سجل المزوّدين (الإخفاقات فقط):", " | ".join(fails[-10:]) or "كل الطلبات نجحت من أول مزوّد", flush=True)
        data["_review"] = review
        dl.write_json(path, to_lesson(data, cands, day))   # نقطة حفظ 1: نص الدرس المُتحقَّق منه
    return path


def main(argv: list[str] | None = None) -> int:
    """المراحل: text (Gemini + تحقق) ← نقطة حفظ ← audio (ElevenLabs، كل بضعة ملفات نقطة حفظ). كل مرحلة قابلة للاستئناف:
    النص المُتحقَّق منه لا يُعاد توليده، والصوت يُولَّد للناقص فقط (بصمة المحتوى) فلا يتكرر صرف الرصيد."""
    import reliability as rel
    argv = argv if argv is not None else sys.argv[1:]
    stage = argv[argv.index("--stage") + 1] if "--stage" in argv else "all"
    day = dl.now_local().strftime("%Y-%m-%d")
    rel.mark_start(day)
    outcome = "failed"
    try:
        path = run(os.environ.get("GEMINI_API_KEY", "").strip())
        rel.checkpoint(f"News lesson text {day}")                      # نقطة حفظ: النص أصبح محفوظًا
        if stage == "text":
            outcome = "text-saved"
            return 0
        ok = nl.generate_audio(path, os.environ.get("ELEVENLABS_API_KEY", "").strip(), checkpoint=lambda: rel.checkpoint(f"News lesson audio {day}"))
        outcome = "published" if ok else "audio-incomplete"
    except nl.Expired as e:
        print(f"::notice title=انتهت المدة::{e}")
        dl.summary(f"⏹ {e}")
        outcome = "expired"
        return 0
    except nl.Critical as e:  # خطر مالي حقيقي: بلاغ فوري وحيد (لا يتكرر)
        import notify_failure as nf
        nf.alert_critical("financial", str(e))
        print(f"::error title=خطر مالي::{e}")
        nl.record_stop(str(e))
        dl.summary(f"🚨 {e}")
        outcome = "stopped-critical"
        return 2
    except nl.Stop as e:
        print(f"::warning title=محاولة لم تكتمل (ستُعاد تلقائيًا)::{e}"[:900])
        nl.record_stop(str(e))
        dl.summary(f"⛔ {e}")
        outcome = "stopped"
        return 2
    finally:
        rel.mark_end(day, outcome)
    dl.summary("✅ درس اليوم جاهز" if ok else "⚠️ الصوت ناقص؛ لن يُنشر")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
