"""المراجع النهائي (OpenAI gpt-6.2-sol عبر Responses API) للدرس كاملًا قبل الصوت والنشر.

المبادئ (كلها مُختبَرة):
- Gemini وGroq يبقيان مزوّدَي التوليد؛ هذا مراجع أخير فقط. أي فشل/انتهاء/نفاد سقف ⇒ يُعاد الدرس المُراجَع مسبقًا كما هو (لا انقطاع).
- سجل إنفاق دائم (audio/openai-ledger.json) يُحفظ في المستودع عبر نقاط الحفظ: سقف شهري 1.80$ وسقف تراكمي 4.50$ (يشمل الاختبار).
- تُحجز أسوأ كلفة ممكنة للطلب قبل إرساله وتُثبَّت في السجل؛ ثم تُستبدل بالكلفة الفعلية من usage. لا إعادة إرسال لنفس المدخلات (نقطة حفظ في المسودة).
- المفتاح من متغير البيئة OPENAI_API_KEY فقط؛ لا يُطبع ولا يُخزَّن، وتُنقّى كل رسائل الخطأ.
- لا شراء رصيد ولا ترقية تلقائية: البرنامج لا يملك أي وسيلة لذلك.
"""
from __future__ import annotations

import copy
import json
import math
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import daily_lesson as dl  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config" / "openai_review.json"
LEDGER_NAME = "openai-ledger.json"
KEY_PATTERN = re.compile(r"(sk-[A-Za-z0-9_\-]{8,}|Bearer\s+[A-Za-z0-9_\-\.]{8,})")
EPS = 1e-9


class Unavailable(Exception):
    """المراجعة لن تُجرى (سبب بشري قصير)؛ الدرس يُكمل بمراجعة Gemini/Groq المجانية."""


def sanitize(text: str, key: str = "") -> str:
    t = KEY_PATTERN.sub("[مخفي]", str(text))
    if key and len(key) >= 8:
        t = t.replace(key, "[مخفي]")
    return t[:300]


def config() -> dict:
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def ledger_path() -> Path:
    return Path(dl.ROOT) / "audio" / LEDGER_NAME


# ---------------------------------------------------------------------------------------------- السجل
def empty_ledger() -> dict:
    return {"version": 1, "total_spent_usd": 0.0, "months": {}, "days": {}, "reservations": {}, "calls": [], "locked": "", "last_error": ""}


def load_ledger() -> dict:
    d = dl.read_json(ledger_path(), None)
    if not isinstance(d, dict):
        return empty_ledger()
    base = empty_ledger()
    base.update(d)
    return base


def save_ledger(led: dict) -> None:
    dl.write_json(ledger_path(), led)


def month_of(day: str) -> str:
    return day[:7]


def reserved_total(led: dict, month: str | None = None) -> float:
    return sum(r["usd"] for r in led["reservations"].values() if month is None or r["month"] == month)


def cost_usd(cfg: dict, input_tokens: int, cached_tokens: int, output_tokens: int, multiplier: float = 1.0) -> float:
    p = cfg["pricing"]
    inp_m, out_m = 1.0, 1.0
    if input_tokens > p["long_context_threshold_tokens"]:
        inp_m, out_m = p["long_input_multiplier"], p["long_output_multiplier"]
    cached = min(max(cached_tokens, 0), input_tokens)
    usd = ((input_tokens - cached) * p["input"] + cached * p["cached_input"]) * inp_m + output_tokens * p["output"] * out_m
    return usd / 1_000_000 * multiplier


def worst_case_usd(cfg: dict, prompt_chars: int) -> tuple[float, int]:
    """أسوأ كلفة: المدخلات مقدَّرة بمتحفظ (حرف ÷ 2 ≈ توكن أو أكثر، بلا خصم تخزين مؤقت) + كامل max_output_tokens بسعر المخرجات."""
    est_in = math.ceil(prompt_chars / 2) + 200
    return cost_usd(cfg, est_in, 0, int(cfg["max_output_tokens"])), est_in


def reserve(led: dict, cfg: dict, day: str, digest: str, prompt_chars: int) -> tuple[str, float]:
    if led.get("locked"):
        raise Unavailable(f"مُجمَّد: {led['locked']}")
    worst, _ = worst_case_usd(cfg, prompt_chars)
    month = month_of(day)
    spent_month = float(led["months"].get(month, 0.0))
    if spent_month + reserved_total(led, month) + worst > float(cfg["monthly_cap_usd"]) + EPS:
        raise Unavailable(f"السقف الشهري {cfg['monthly_cap_usd']}$ (أُنفق {spent_month:.4f}$ + حجز {worst:.4f}$)")
    if float(led["total_spent_usd"]) + reserved_total(led) + worst > float(cfg["total_cap_usd"]) + EPS:
        raise Unavailable(f"السقف التراكمي {cfg['total_cap_usd']}$ (أُنفق {float(led['total_spent_usd']):.4f}$ + حجز {worst:.4f}$)")
    drec = led["days"].setdefault(day, {"requests": 0, "digests": []})
    if digest in drec["digests"]:
        raise Unavailable("هذه المدخلات رُوجعت من قبل (لا مراجعة مدفوعة مكررة)")
    if drec["requests"] >= int(cfg["max_requests_per_day"]):
        raise Unavailable(f"بلغ عدد الطلبات المدفوعة اليوم {drec['requests']}")
    rid = f"{day}#{drec['requests'] + 1}"
    led["reservations"][rid] = {"usd": round(worst, 6), "month": month, "digest": digest, "at": dl.now_local().isoformat(timespec="seconds")}
    drec["requests"] += 1
    drec["digests"].append(digest)
    return rid, worst


def settle(led: dict, rid: str, actual: float, record: dict) -> None:
    r = led["reservations"].pop(rid)
    led["months"][r["month"]] = round(float(led["months"].get(r["month"], 0.0)) + actual, 6)
    led["total_spent_usd"] = round(float(led["total_spent_usd"]) + actual, 6)
    led["calls"] = (led["calls"] + [{**record, "id": rid, "usd": round(actual, 6)}])[-60:]
    if actual > r["usd"] + EPS:
        led["locked"] = f"الكلفة الفعلية {actual:.4f}$ تجاوزت الحجز {r['usd']:.4f}$ (تغيّر تسعير أو استخدام؟): تجميد حتى مراجعة يدوية"


def release(led: dict, rid: str) -> None:
    """فشل قاطع بلا فوترة (رفض من الخادم قبل المعالجة): يُلغى الحجز ويُعاد عدّاد اليوم."""
    r = led["reservations"].pop(rid, None)
    if r:
        d = led["days"].get(rid.split("#")[0])
        if d:
            d["requests"] = max(0, d["requests"] - 1)
            # الملخّص يبقى في digests: لا نعيد الإرسال الفوري لنفس المدخلات في نفس اليوم إلا بعد تغيّرها


def charge_unknown(led: dict, rid: str, note: str) -> None:
    """انقطاع/مهلة بعد الإرسال: قد تكون الفوترة حدثت؛ نحتسب أسوأ حالة (متحفظ) ولا نعيد الإرسال."""
    r = led["reservations"].get(rid)
    if r:
        settle(led, rid, float(r["usd"]), {"status": "unknown", "note": note[:120]})


# ---------------------------------------------------------------------------------------------- الطلب
SYSTEM = """You are the final quality reviewer of a private English-learning lesson built from Al Jazeera English RSS items (title + one-sentence description). The learner is an Arabic speaker at CEFR B1-B2.
Review the WHOLE lesson and return ONLY corrections, as JSON. Rules:
1. FACTS: every fact, name, number, date and attribution must come from the supplied source items of that story. Remove or soften anything the source does not support; never add facts, causes, quotes or analysis. Keep hedging ("reportedly", "said").
2. ENGLISH: clear, natural B1-B2 English; neutral news tone; the headline is ours (short, sentence case).
3. ARABIC: natural, professional Modern Standard Arabic as in a quality news desk: contextual meaning, never word-by-word; preserve names, numbers (keep digits), political nuance and attribution; no English words or foreign scripts except established acronyms. Correct mistranslations, awkward phrasing, wrong terminology, wrong gender/number agreement.
4. VOCABULARY and FLASHCARDS: each word's Arabic meaning must be the meaning in THIS story context; examples must be simple, correct English with a correct Arabic translation. Fix wrong meanings. Do not change the English word itself.
5. GLOSSARY values: contextual Arabic meanings of the words as used in the lesson. EXERCISES: correct English question, correct Arabic question, exactly one right option at the stated answer index.
6. Be minimal: change only what is wrong or clearly improvable. If a field is fine, do not list it.
Output JSON only: {"corrections":[{"path":"<dot path>","new":<string or integer>,"reason":"<=12 words"}]}
Allowed dot paths: stories.N.headline | stories.N.summary | stories.N.headline_ar | stories.N.summary_ar | stories.N.topic_ar | words.N.ar | words.N.example_en | words.N.example_ar | glossary.<word> | exercises.N.question | exercises.N.question_ar | exercises.N.options.M | exercises.N.answer (N, M are zero-based indexes). If everything is fine return {"corrections":[]}."""

PATH_RE = re.compile(
    r"^(stories\.\d+\.(headline|summary|headline_ar|summary_ar|topic_ar)"
    r"|words\.\d+\.(ar|example_en|example_ar)"
    r"|glossary\.[A-Za-z][A-Za-z'’\-]*"
    r"|exercises\.\d+\.(question|question_ar|options\.\d+|answer))$")


def review_payload(data: dict, cands: list[dict]) -> dict:
    by_id = {c["id"]: c for c in cands}
    stories = []
    for s in data["stories"]:
        stories.append({**{k: s.get(k, "") for k in ("headline", "summary", "headline_ar", "summary_ar", "topic_ar")},
                        "source_items": [{"title": by_id[i]["title"], "description": by_id[i]["desc"]} for i in s["news_ids"] if i in by_id]})
    return {"stories": stories, "words": [{k: w.get(k, "") for k in ("en", "ar", "example_en", "example_ar")} for w in data["words"]],
            "glossary": data.get("glossary", {}), "exercises": data.get("exercises", [])}


def build_request(cfg: dict, payload: dict) -> tuple[dict, str]:
    user = "LESSON TO REVIEW (JSON):\n" + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    body = {"model": cfg["model"], "instructions": SYSTEM, "input": user, "max_output_tokens": int(cfg["max_output_tokens"]),
            "reasoning": {"effort": cfg["reasoning_effort"]}, "text": {"format": {"type": "json_object"}}, "store": False}
    return body, user


def digest_of(payload: dict) -> str:
    import hashlib
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:20]


class Definitive(Exception):
    """رد HTTP قاطع من الخادم (لم تُنفَّذ معالجة مفوترة)."""


def http_post(cfg: dict, body: dict, key: str, opener=urllib.request.urlopen) -> dict:
    req = urllib.request.Request(cfg["endpoint"], data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    try:
        with opener(req, timeout=int(cfg["timeout_seconds"])) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = json.loads(e.read().decode("utf-8")).get("error", {}).get("message", "")
        except Exception:
            pass
        raise Definitive(sanitize(f"HTTP {e.code} {detail}", key)) from None


def parse_response(resp: dict) -> tuple[dict, dict]:
    """(corrections_json, usage) — يرفع ValueError إن لم يكتمل الرد أو لم يكن JSON صالحًا."""
    usage = resp.get("usage") or {}
    if resp.get("status") not in (None, "completed"):
        raise ValueError(f"الرد غير مكتمل ({resp.get('status')})")
    text = ""
    for item in resp.get("output", []) or []:
        if item.get("type") == "message":
            for part in item.get("content", []) or []:
                if part.get("type") == "output_text":
                    text += part.get("text", "")
    try:
        out = json.loads(text)
    except ValueError:
        raise ValueError("الرد ليس JSON صالحًا") from None
    if not isinstance(out, dict) or not isinstance(out.get("corrections"), list):
        raise ValueError("بنية الرد غير متوقعة")
    return out, usage


def usage_cost(cfg: dict, resp: dict) -> tuple[float, dict]:
    u = resp.get("usage") or {}
    i, o = int(u.get("input_tokens", 0)), int(u.get("output_tokens", 0))
    c = int((u.get("input_tokens_details") or {}).get("cached_tokens", 0))
    mult = 1.0
    tier = str(resp.get("service_tier") or "default").lower()
    if tier not in ("default", "auto", "standard"):
        mult = 6.0                                    # مستوى أسرع/أغلى غير مطلوب: نحتسبه بأعلى مضاعف معلن
    r = int((u.get("output_tokens_details") or {}).get("reasoning_tokens", 0))
    return cost_usd(cfg, i, c, o, mult), {"input_tokens": i, "cached_tokens": c, "output_tokens": o, "reasoning_tokens": r, "tier": tier}


# ---------------------------------------------------------------------------------------------- التطبيق
def _set(data: dict, path: str, value) -> bool:
    parts = path.split(".")
    cur = data
    for p in parts[:-1]:
        if isinstance(cur, list):
            if not p.isdigit() or int(p) >= len(cur):
                return False
            cur = cur[int(p)]
        elif isinstance(cur, dict):
            if p not in cur:
                return False
            cur = cur[p]
        else:
            return False
    last = parts[-1]
    if isinstance(cur, list):
        if not last.isdigit() or int(last) >= len(cur):
            return False
        cur[int(last)] = value
        return True
    if isinstance(cur, dict):
        if last not in cur:
            return False
        cur[last] = value
        return True
    return False


def apply_corrections(data: dict, corrections: list, validate) -> tuple[dict, dict]:
    """يطبّق التصحيحات واحدًا واحدًا؛ يُرفض كل تصحيح يكسر التحقق الكامل نفسه (الذي يُطبَّق على Gemini وGroq). يرجع (data, تقرير)."""
    cur = copy.deepcopy(data)
    applied, rejected = [], []
    for c in corrections[:60]:
        path, new = str(c.get("path", "")), c.get("new")
        ok_type = isinstance(new, str) and new.strip() or (path.endswith(".answer") and isinstance(new, int) and not isinstance(new, bool))
        if not PATH_RE.match(path) or not ok_type:
            rejected.append((path[:60], "path/type"))
            continue
        trial = copy.deepcopy(cur)
        old_ok = _set(trial, path, new.strip() if isinstance(new, str) else new)
        if not old_ok:
            rejected.append((path[:60], "missing"))
            continue
        errs = validate(trial)
        if errs:
            rejected.append((path[:60], errs[0][:80]))
            continue
        if trial != cur:
            cur = trial
            applied.append({"path": path, "reason": str(c.get("reason", ""))[:80]})
    return cur, {"applied": applied, "rejected": rejected[:20]}


def review(data: dict, cands: list[dict], day: str, validate, draft: dict, save_draft, checkpoint, key: str | None = None,
           opener=urllib.request.urlopen, cfg: dict | None = None) -> tuple[dict, dict]:
    """يرجع (data بعد التصحيح أو كما هي، تقرير). لا يرفع استثناءً أبدًا: أي مشكلة ⇒ تقرير fallback والدرس كما هو."""
    cfg = cfg or config()
    key = (key if key is not None else os.environ.get("OPENAI_API_KEY", "")).strip()
    rep = {"provider": "openai", "model": cfg["model"], "status": "skipped"}
    if not cfg.get("enabled"):
        rep["reason"] = "معطّل في الإعداد"
        return data, rep
    if not key:
        rep["reason"] = "OPENAI_API_KEY غير متوفر"
        return data, rep
    try:
        import news_lesson as nl
        nl.check_not_expired()
    except Exception as e:  # noqa: BLE001 - انتهاء فترة التشغيل (8 يونيو 2027) = لا مراجعة مدفوعة
        rep["reason"] = sanitize(e, key)
        return data, rep
    payload = review_payload(data, cands)
    digest = digest_of(payload)
    saved = draft.get("openai")
    try:
        if isinstance(saved, dict) and saved.get("digest") == digest and saved.get("status") == "done":
            resp_json = saved["corrections"]            # نقطة حفظ: لا دفع مرة ثانية
            rep["reused_checkpoint"] = True
        elif isinstance(saved, dict) and saved.get("digest") == digest:
            raise Unavailable(f"طلب سابق بلا نتيجة محفوظة ({saved.get('status')}): لا إعادة إرسال مدفوعة")
        else:
            led = load_ledger()
            body, user = build_request(cfg, payload)
            rid, worst = reserve(led, cfg, day, digest, len(SYSTEM) + len(user))
            save_ledger(led)
            draft["openai"] = {"digest": digest, "status": "sent", "reservation": rid}
            save_draft(draft)
            if not checkpoint("OpenAI review reservation"):      # في CI: الحجز لا يُعتمد إن لم يُحفظ في المستودع
                if os.environ.get("CHECKPOINT_COMMIT") == "1":
                    release(led, rid)
                    save_ledger(led)
                    draft.pop("openai", None)
                    save_draft(draft)
                    raise Unavailable("تعذّر حفظ حجز الميزانية في المستودع: لا طلب")
            try:
                resp = http_post(cfg, body, key, opener=opener)
            except Definitive as e:
                release(led, rid)
                led["last_error"] = str(e)[:200]
                save_ledger(led)
                draft["openai"] = {"digest": digest, "status": "rejected", "error": str(e)[:200]}
                save_draft(draft)
                checkpoint("OpenAI review rejected")
                raise Unavailable(str(e)) from None
            except Exception as e:  # noqa: BLE001 - مهلة/انقطاع بعد الإرسال: أسوأ حالة محتسبة
                charge_unknown(led, rid, sanitize(e, key))
                led["last_error"] = sanitize(e, key)
                save_ledger(led)
                draft["openai"] = {"digest": digest, "status": "unknown", "error": sanitize(e, key)}
                save_draft(draft)
                checkpoint("OpenAI review unknown")
                raise Unavailable("انقطاع بعد الإرسال (حُسبت أسوأ كلفة)") from None
            actual, used = usage_cost(cfg, resp)
            settle(led, rid, actual, {"status": "ok", **used, "day": day})
            led["last_error"] = ""
            try:
                resp_json, _ = parse_response(resp)
                draft["openai"] = {"digest": digest, "status": "done", "corrections": resp_json, "usage": used, "usd": round(actual, 6)}
            except ValueError as e:
                draft["openai"] = {"digest": digest, "status": "invalid", "error": str(e)}
                save_ledger(led)
                save_draft(draft)
                checkpoint("OpenAI review invalid response")
                raise Unavailable(f"رد غير صالح: {e} (الكلفة {actual:.4f}$ محتسبة)") from None
            save_ledger(led)
            save_draft(draft)
            checkpoint("OpenAI review result")
            rep["usd"] = round(actual, 6)
            rep["usage"] = used
        new, info = apply_corrections(data, resp_json.get("corrections", []), validate)
        rep.update({"status": "done", "corrections": len(info["applied"]), "rejected": len(info["rejected"]), "applied": info["applied"][:30]})
        return new, rep
    except Unavailable as e:
        rep["status"] = "fallback"
        rep["reason"] = sanitize(e, key)
        return data, rep
    except Exception as e:  # noqa: BLE001 - لا شيء هنا يجوز أن يعطّل الدرس اليومي
        rep["status"] = "fallback"
        rep["reason"] = "خطأ غير متوقع: " + sanitize(type(e).__name__ + ": " + str(e), key)
        return data, rep


def public_summary(rep: dict) -> dict:
    """ما يُسجَّل في الدرس المنشور: بلا مفاتيح ولا نصوص طويلة."""
    keep = {k: rep[k] for k in ("provider", "model", "status", "corrections", "rejected", "usd") if k in rep}
    if rep.get("status") == "fallback" and rep.get("reason"):
        keep["reason"] = str(rep["reason"])[:120]
    return keep
