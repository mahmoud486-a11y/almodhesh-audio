"""الدرس اليومي على أجزاء صغيرة مستقلة قابلة للاستئناف (بدل طلب ضخم واحد).

الأجزاء: select (اختيار الأخبار) ← story:1..N (خبر خبر) ← words (20 كلمة) ← glossary:k (قاموس النص على دفعات) ← exercises.
كل جزء يُتحقَّق منه وحده بنفس قواعد الإنتاج (names/numbers/عناوين/أمثلة/قاموس) ثم يُحفظ فورًا في مسودة اليوم
(audio/drafts/YYYY-MM-DD.json). أي تشغيلة لاحقة تُكمل الناقص فقط ولا تعيد ما اكتمل، ويبقى الفحص الكامل النهائي
(news_daily.validate) كما هو بلا تخفيف قبل كتابة الدرس. المزوّدون: Gemini المجاني ثم Groq المجاني (إن وُجد مفتاحه) ثم نماذج Gemini الأخف.
لا شيء مدفوع: لا فوترة ولا بدائل مدفوعة؛ Groq بحد يومي ذاتي وبلا إعادة عند 429."""
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import daily_lesson as dl  # noqa: E402
import news_lesson as nl  # noqa: E402
import news_daily as nd  # noqa: E402

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODELS = [m for m in os.environ.get("GROQ_MODELS", "openai/gpt-oss-120b").split(",") if m.strip()]
GROQ_DAILY_MAX = 80       # سقف ذاتي لطلبات Groq في اليوم (الحد المجاني المقاس فعليًا: 100 طلب/يوم و8000 رمز/دقيقة)
GROQ_PACE = 3             # ثوانٍ بين طلبات Groq؛ والتهدئة الفعلية تتبع ترويسات الرموز المتبقية
GROQ_MAX_TOKENS = {"select": 500, "story": 1400, "words": 3200, "glossary": 2200, "exercises": 1600}
GROQ_RETRY_WAIT_MAX = 70  # 429 بسبب حد الدقيقة (ينتهي خلال ثوانٍ): انتظار واحد ثم إعادة واحدة؛ 429 اليومي (ساعات) = توقف فورًا
GLOSSARY_CHUNK = 45
DRAFT_KEEP_DAYS = 3


def drafts_dir() -> Path:
    return dl.ROOT / "audio" / "drafts"


def groq_usage_path() -> Path:
    return dl.ROOT / "audio" / "groq-usage.json"


# ---------------------------------------------------------------- المسودة (حفظ كل جزء مكتمل)
def draft_path(day: str) -> Path:
    return drafts_dir() / f"{day}.json"


def load_draft(day: str) -> dict:
    d = dl.read_json(draft_path(day), None)
    return d if isinstance(d, dict) and d.get("day") == day else {"day": day, "version": 1}


def save_draft(draft: dict) -> None:
    dl.write_json(draft_path(draft["day"]), draft)


def prune_drafts(day: str) -> None:
    keep_from = (dl.datetime.strptime(day, "%Y-%m-%d") - timedelta(days=DRAFT_KEEP_DAYS)).strftime("%Y-%m-%d") if hasattr(dl, "datetime") else ""
    if not keep_from or not drafts_dir().exists():
        return
    for p in drafts_dir().glob("20??-??-??.json"):
        if p.stem < keep_from:
            p.unlink()


# ---------------------------------------------------------------- Groq (مجاني فقط)
def groq_calls_today(day: str) -> int:
    return int((dl.read_json(groq_usage_path(), {}) or {}).get(day, 0))


def groq_count(day: str) -> None:
    u = dl.read_json(groq_usage_path(), {}) or {}
    u = {k: v for k, v in u.items() if k >= day[:8] + "00"}  # يحتفظ بالشهر الحالي فقط
    u[day] = int(u.get(day, 0)) + 1
    dl.write_json(groq_usage_path(), u)


def _secs(v) -> float:
    """"1h55m12s" / "52.095s" / "18" → ثوانٍ (غير مفهوم = 0)."""
    try:
        m = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m)?(?:([\d.]+)s?)?", str(v).strip())
        return int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + float(m.group(3) or 0) if m else 0.0
    except (ValueError, AttributeError):
        return 0.0


def _hdr(h, name):
    try:
        return h.get(name) if h is not None else None
    except Exception:
        return None


def call_groq(text: str, api_key: str, opener=urllib.request.urlopen, models: list[str] | None = None, deadline: float | None = None,
              clock=time.monotonic, day: str | None = None, sleep=time.sleep, pace: float = GROQ_PACE, timeout: int = 60) -> dict:
    """طلب واحد إلى Groq (الطبقة المجانية). 429/أي خطأ = Stop فورًا بلا إعادة (الانتقال للمزوّد التالي). لا معاملات مدفوعة. لا يطبع المفتاح."""
    day = day or dl.now_local().strftime("%Y-%m-%d")
    if not api_key:
        raise nl.Stop("Groq: لا مفتاح")
    if groq_calls_today(day) >= GROQ_DAILY_MAX:
        raise nl.Stop(f"Groq: بلغ السقف الذاتي اليومي ({GROQ_DAILY_MAX} طلبًا)")
    if deadline is not None and clock() >= deadline:
        raise nl.Stop("Groq: انتهت الميزانية الزمنية للتشغيلة")
    model = (models or GROQ_MODELS)[0]
    m = re.search(r"\[\[PART:(\w+)", text)
    payload = {"model": model, "messages": [{"role": "system", "content": "You are a careful bilingual (English/Arabic) news editor. Reply with valid JSON only."},
                                            {"role": "user", "content": text}],
               "response_format": {"type": "json_object"}, "temperature": 0.2,
               "max_completion_tokens": GROQ_MAX_TOKENS.get(m.group(1) if m else "", 3000)}
    if "gpt-oss" in model:
        payload["reasoning_effort"] = "low"      # أقل رموز استدلال = أقل استهلاكًا لحد الرموز المجاني
    body = json.dumps(payload).encode()
    req = urllib.request.Request(GROQ_URL, data=body, method="POST",
                                 headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json", "User-Agent": "almodhesh-personal-learning/1.0"})
    for attempt in (1, 2):
        groq_count(day)
        if pace:
            sleep(pace)
        try:
            resp = opener(req, timeout=timeout)
            h = getattr(resp, "headers", None)
            data = json.load(resp)
            content = re.sub(r"<think>.*?</think>", "", data["choices"][0]["message"]["content"], flags=re.S).strip()  # نماذج الاستدلال قد تُلحق تفكيرها
            out = json.loads(content)
            left, reset = _hdr(h, "x-ratelimit-remaining-tokens"), _secs(_hdr(h, "x-ratelimit-reset-tokens"))
            if left is not None and str(left).isdigit() and int(left) < 4000 and 0 < reset <= GROQ_RETRY_WAIT_MAX:
                sleep(reset + 1)                  # نترك نافذة الدقيقة تتجدد قبل الطلب التالي بدل أن نصطدم بـ429
            return out
        except urllib.error.HTTPError as e:
            wait = _secs(_hdr(getattr(e, "headers", None), "retry-after"))
            if e.code == 429 and attempt == 1 and 0 < wait <= GROQ_RETRY_WAIT_MAX and groq_calls_today(day) < GROQ_DAILY_MAX \
                    and not (deadline is not None and clock() + wait >= deadline):
                sleep(wait + 1)
                continue
            detail = ""
            try:
                detail = json.loads(e.read() or b"{}").get("error", {}).get("message", "")[:160]
            except Exception:
                pass
            raise nl.Stop(f"Groq {model}: HTTP {e.code} {detail}".strip()) from None
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise nl.Stop(f"Groq {model}: {type(e).__name__}") from None
        except (KeyError, IndexError, ValueError, TypeError) as e:
            raise nl.Stop(f"Groq {model}: bad response {type(e).__name__}") from None
    raise nl.Stop(f"Groq {model}: rate limited")


# ---------------------------------------------------------------- سلسلة المزوّدين
class Chain:
    """يجرّب المزوّدين بالترتيب لكل جزء: Gemini الأساسي ← Groq ← Gemini الأساسي (بملاحظات الرفض) ← Gemini الأخف.
    مزوّد يفشل فشلًا ناقلًا (مهلة/503/429/استجابة مشوّهة) مرتين في التشغيلة يُتجاوز لباقيها حتى لا نضيع الوقت على مزوّد معطّل."""

    def __init__(self, gemini, gemini_key: str, groq=None, groq_key: str = "", deadline: float | None = None, clock=time.monotonic, models=None, groq_models=None, pass_deadline: bool = True):
        self.gemini, self.gemini_key, self.groq, self.groq_key = gemini, gemini_key, groq, groq_key
        self.deadline, self.clock, self.pass_deadline = deadline, clock, pass_deadline
        gm = list(models or nd.MODELS)
        self.sequence = [("gemini", gm[0])] + ([("groq", m) for m in (groq_models or GROQ_MODELS)[:2]] if (groq and groq_key) else []) \
            + [("gemini", gm[0])] + ([("groq", (groq_models or GROQ_MODELS)[0])] if (groq and groq_key) else []) + [("gemini", m) for m in gm[1:]]
        self.failures: dict[tuple[str, str], int] = {}
        self.history: list[str] = []

    def alive(self, p) -> bool:
        return self.failures.get(p, 0) < 2

    def ask(self, text: str, validate_fn) -> dict:
        """يعيد أول رد صالح وفق validate_fn (قائمة أخطاء فارغة). وإلا nl.Stop بسجل كل المحاولات."""
        errs: list[str] = []
        tried = 0
        for p in self.sequence:
            if self.deadline is not None and self.clock() >= self.deadline:
                self.history.append("انتهت الميزانية الزمنية للتشغيلة")
                break
            if not self.alive(p):
                continue
            prompt = text + ("\n\nYour previous answer was rejected for: " + "; ".join(errs[:10]) + ". Fix these exactly." if errs and not errs[0].startswith("provider:") else "")
            kind, model = p
            try:
                kw = {"deadline": self.deadline} if (self.deadline is not None and self.pass_deadline) else {}
                data = (self.gemini(prompt, self.gemini_key, models=[model], **kw) if kind == "gemini"
                        else self.groq(prompt, self.groq_key, models=[model], **kw))
            except nl.Stop as e:
                self.failures[p] = self.failures.get(p, 0) + 1
                self.history.append(f"{kind}:{model}: {e}"[:200])
                errs = ["provider: " + str(e)[:100]]
                tried += 1
                continue
            e2 = validate_fn(data)
            self.history.append(f"{kind}:{model}: " + ("ok" if not e2 else "; ".join(e2)[:240]))
            if not e2:
                return data
            errs = e2
            tried += 1
        raise nl.Stop("تعذّر إكمال الجزء: " + " || ".join(self.history[-6:]))


# ---------------------------------------------------------------- مطالبات الأجزاء
def sources_text(by_id: dict, ids: list[int]) -> str:
    return "\n".join(f'- [{"video" if by_id[i]["video"] else "article"}] {by_id[i]["title"]} — {by_id[i]["desc"]}' for i in ids)


def select_prompt(cands: list[dict], today: str, count: int) -> str:
    rows = "\n".join(f'{c["id"]}. [{"video" if c["video"] else "article"}] {c["title"]} — {c["desc"]}' for c in cands)
    n = nd.WORDS.get(count, str(count)).lower()
    return f"""[[PART:select]] You prepare a private English-learning lesson from Al Jazeera English headlines of {today}.
CANDIDATES (title — one-sentence description; this is ALL the information you have):
{rows}

Choose the {n} most significant global news events of the day: major international developments with substantial global impact, most likely to stay in television coverage through the day and evening (prefer world politics, conflict, diplomacy, economy and major public-affairs stories; avoid minor events, duplicates, crime curiosities, science or sport features).
Selection signals (you only see the RSS, so never claim a story was shown on any TV programme): prefer stories that have a [video] item, or several candidates about the same event; apply no category or region quotas.
For each story give "news_ids": 1-3 candidate ids about the SAME event (the first is the main one). No id may appear twice.
Return JSON only: {{"stories":[{{"news_ids":[int]}}x{count}]}}"""


def story_prompt(n: int, ids: list[int], by_id: dict, original: bool, cap: int) -> str:
    headline_rule = ("\"headline\" must be the first source title copied EXACTLY, character for character." if original else
                     "\"headline\": write your OWN short neutral English headline (4-12 words) in your own words, in sentence case (only the first word and proper names capitalized); do NOT copy the source title.")
    return f"""[[PART:story:{n}]] You prepare one news item of a private English-learning lesson (CEFR B1–B2).
SOURCES (this is ALL the information you have):
{sources_text(by_id, ids)}

{headline_rule}
"summary": write TWO clear B1–B2 sentences (one only if the sources hold too little) using ONLY facts stated in the sources. Write every name EXACTLY in the form it appears in the sources: do NOT expand abbreviations (e.g. Fed, EU, UN, US), do NOT turn a country into a demonym or the reverse, and do NOT shorten or lengthen a name. NEVER add any name (not even a first name or a title), number, place, date or claim not in them. No filler, no vague phrases.
{nd.ARABIC_STYLE}
Give "headline_ar" and "summary_ar", and "topic_ar" (very short Arabic label).
LENGTH: English headline+summary plus Arabic headline+summary together must be at most {cap} characters. Shorter is fine.
Return JSON only: {{"headline":"...","headline_ar":"...","summary":"...","summary_ar":"...","topic_ar":"..."}}"""


def words_prompt(texts: list[str]) -> str:
    body = "\n".join(f"{i}. {t}" for i, t in enumerate(texts, 1))
    need = nd.min_words_per_story(len(texts))
    spread = (f" Take about {20 // len(texts)} words from EACH numbered text and at least {need} from every one." if need else "")
    return f"""[[PART:words]] From these English news texts (the lesson), choose exactly 20 distinct useful nouns/verbs/adjectives (no function words, no possessive forms like "minister's", no proper names).{spread}
{nd.ARABIC_STYLE} For each word give its Arabic meaning AS USED in the text (contextual, not the first dictionary sense), and a natural Arabic translation of the example.
TEXTS:
{body}
Each "en" must be a word exactly as it appears in the texts, lowercase. EXAMPLES rule — {nd.EXAMPLE_STYLE}
Return JSON only: {{"words":[{{"en":"...","ar":"Arabic meaning in this context","example_en":"one natural example sentence that uses this exact word","example_ar":"its accurate Arabic translation"}}x20]}}"""


def glossary_prompt(tokens: list[str], texts: list[str]) -> str:
    return f"""[[PART:glossary]] Give a short Arabic meaning (as used in these news texts) for each listed English word.
TEXTS:
{chr(10).join(texts)}
WORDS: {", ".join(tokens)}
Return JSON only: {{"glossary":{{"word":"short Arabic meaning"}}}} with every listed word as a lowercase key."""


def exercises_prompt(texts: list[str]) -> str:
    return f"""[[PART:exercises]] Write exactly 3 multiple-choice questions testing the main idea or a detail of these English news texts (answerable from the texts only).
TEXTS:
{chr(10).join(texts)}
Return JSON only: {{"exercises":[{{"question":"English question","question_ar":"Arabic question","options":["4 distinct options"],"answer":0-3}}x3]}}"""


# ---------------------------------------------------------------- فحص كل جزء بقواعد الإنتاج نفسها
def check_select(data: dict, cands: list[dict], count: int) -> list[str]:
    st = (data or {}).get("stories")
    if not isinstance(st, list) or len(st) != count:
        return [f"need {count} stories, got {len(st) if isinstance(st, list) else 0}"]
    valid = {c["id"] for c in cands}
    errs, seen = [], []
    for n, s in enumerate(st, 1):
        ids = (s or {}).get("news_ids") if isinstance(s, dict) else None
        if not isinstance(ids, list) or not ids or len(ids) > 3 or not all(isinstance(i, int) and i in valid for i in ids):
            errs.append(f"story {n}: invalid news_ids")
            continue
        seen += ids
    if len(seen) != len(set(seen)):
        errs.append("stories must come from different candidates (no id repeated)")
    elif not errs and len({s["news_ids"][0] for s in st}) != count:
        errs.append("stories must come from different candidates (no id repeated)")
    return errs


def check_story(n: int, data: dict, ids: list[int], cands: list[dict], by_id: dict, original: bool, cap: int) -> list[str]:
    if not isinstance(data, dict):
        return [f"story {n}: not an object"]
    s = {**{k: str(data.get(k, "")) for k in ("headline", "headline_ar", "summary", "summary_ar", "topic_ar")}, "news_ids": ids}
    feed_text = " ".join(f'{c["title"]} {c["desc"]}' for c in cands).lower()
    errs, pair = nd.story_errors(n, s, by_id, feed_text, original)
    if pair and len(pair[0]) + len(pair[1]) > cap:
        errs.append(f"story {n}: too long ({len(pair[0]) + len(pair[1])} chars; limit {cap})")
    return errs


def check_words(data: dict, texts: list[str]) -> list[str]:
    words = (data or {}).get("words") if isinstance(data, dict) else None
    if not isinstance(words, list):
        return ["words missing"]
    toks = {t for en in texts for t in dl.tokens(en)}
    errs = nd.distribution_errors(words, texts)
    lowered = [str(w.get("en", "")).strip().lower() for w in words if isinstance(w, dict)]
    if len(words) != 20 or len(set(lowered)) != 20:
        errs.append("need exactly 20 distinct words")
    for w in words:
        if not isinstance(w, dict):
            errs.append("word entry invalid")
            continue
        if str(w.get("en", "")).strip().lower() not in toks:
            errs.append(f"word '{w.get('en')}' not in the texts")
        elif not any(nd.occurs(str(w.get("en", "")), t) for t in texts):
            errs.append(f"word '{w.get('en')}' would not appear on any story's flashcards (use the plain form that occurs in the text)")
        if not dl.ARABIC.search(str(w.get("ar", ""))):
            errs.append(f"word '{w.get('en')}' has no Arabic")
        for field in ("ar", "example_ar"):
            if nd.FOREIGN_SCRIPT.search(str(w.get(field, ""))):
                errs.append(f"word '{w.get('en')}': {field} contains non-Arabic script")
        errs += nd.example_errors(w)
    return errs


def check_glossary(data: dict, tokens: list[str]) -> list[str]:
    g = (data or {}).get("glossary") if isinstance(data, dict) else None
    if not isinstance(g, dict):
        return ["glossary missing"]
    have = {str(k).lower() for k, v in g.items() if dl.ARABIC.search(str(v))}
    missing = [t for t in tokens if t not in have]
    return [f"glossary missing: {', '.join(missing[:15])}"] if len(missing) > max(2, len(tokens) // 10) else []


def check_exercises(data: dict) -> list[str]:
    ex = (data or {}).get("exercises") if isinstance(data, dict) else None
    if not isinstance(ex, list) or len(ex) != 3:
        return ["need 3 exercises"]
    errs = []
    for n, e in enumerate(ex, 1):
        e = e if isinstance(e, dict) else {}
        o = [x.strip() for x in e.get("options", []) if isinstance(x, str)]
        if len(o) != 4 or len({x.lower() for x in o}) != 4 or not isinstance(e.get("answer"), int) or not 0 <= e["answer"] <= 3:
            errs.append(f"exercise {n}: invalid options/answer")
        if dl.ARABIC.search(str(e.get("question", ""))) or not dl.ARABIC.search(str(e.get("question_ar", ""))):
            errs.append(f"exercise {n}: question language")
    return errs


# ---------------------------------------------------------------- التجميع
def chunks(items: list[str], size: int) -> list[list[str]]:
    return [items[i:i + size] for i in range(0, len(items), size)]


def build_parts(draft: dict, chain: Chain, cands: list[dict], today: str, count: int, original: bool, budget: int, dictionary: dict,
                on_part=lambda name: None) -> dict:
    """يكمل الأجزاء الناقصة فقط ويحفظ المسودة بعد كل جزء. يعيد dict بنفس شكل رد النموذج الكامل (stories/words/glossary/exercises)."""
    by_id = {c["id"]: c for c in cands}

    def done(name):
        on_part(name)
        save_draft(draft)

    if "selection" not in draft:
        data = chain.ask(select_prompt(cands, today, count), lambda d: check_select(d, cands, count))
        draft["selection"] = [[int(i) for i in s["news_ids"]] for s in data["stories"]]
        done("select")
    cap = max(200, int((budget - 450) / count))   # حصة كل خبر (إنجليزي + عربي) من ميزانية الأحرف، مع هامش للكلمات العشرين
    stories = draft.setdefault("stories", {})
    for n, ids in enumerate(draft["selection"], 1):
        if str(n) in stories:
            continue
        data = chain.ask(story_prompt(n, ids, by_id, original, cap), lambda d, n=n, ids=ids: check_story(n, d, ids, cands, by_id, original, cap))
        stories[str(n)] = {**{k: str(data[k]).strip() for k in ("headline", "headline_ar", "summary", "summary_ar", "topic_ar")}, "news_ids": ids}
        done(f"story:{n}")
    ordered = [stories[str(n)] for n in range(1, count + 1)]
    texts_en = [nd.spoken(s["headline"], s["summary"]) for s in ordered]
    if "words" not in draft:
        data = chain.ask(words_prompt(texts_en), lambda d: check_words(d, texts_en))
        draft["words"] = data["words"]
        done("words")
    toks = sorted({t for en in texts_en for t in dl.tokens(en)})
    gl = draft.setdefault("glossary", {})
    for k, part in enumerate(chunks(toks, GLOSSARY_CHUNK)):
        if str(k) in gl:
            continue
        data = chain.ask(glossary_prompt(part, texts_en), lambda d, part=part: check_glossary(d, part))
        gl[str(k)] = {str(a).lower(): str(b) for a, b in data["glossary"].items() if dl.ARABIC.search(str(b))}
        done(f"glossary:{k}")
    if "exercises" not in draft:
        data = chain.ask(exercises_prompt(texts_en), check_exercises)
        draft["exercises"] = data["exercises"]
        done("exercises")
    glossary = {}
    for t in toks:  # من رد النموذج السياقي؛ وما نقص (حتى 10%) يُسدّ من قاموسك الثابت لا من تخمين
        for chunk in gl.values():
            if t in chunk:
                glossary[t] = chunk[t]
        if t not in glossary and dictionary.get(t) and dl.ARABIC.search(str(dictionary[t])):
            glossary[t] = dictionary[t]
    for w in draft["words"]:
        glossary.setdefault(str(w["en"]).strip().lower(), w["ar"])
    return {"stories": ordered, "words": draft["words"], "glossary": glossary, "exercises": draft["exercises"]}


def invalidate(draft: dict, errs: list[str]) -> None:
    """فشل الفحص النهائي: تُحذف الأجزاء المتهمة وما يعتمد عليها فقط (لا يُعاد ما سلم)، لتُستأنف في التشغيلة التالية."""
    bad = {int(m.group(1)) for e in errs for m in [re.match(r"story (\d+):", e)] if m}
    for n in bad:
        draft.get("stories", {}).pop(str(n), None)
    if bad or any(not e.startswith("story") for e in errs):
        for k in ("words", "glossary", "exercises"):
            draft.pop(k, None)
    if any("budget" in e for e in errs) and not bad:
        longest = max(draft.get("stories", {}), key=lambda k: len(draft["stories"][k]["summary"]), default=None)
        if longest:
            draft["stories"].pop(longest)
    save_draft(draft)
