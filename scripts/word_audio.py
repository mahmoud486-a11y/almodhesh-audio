"""تسجيلات ElevenLabs لكل كلمة يمكن اختيارها من نص الأخبار (للكلمات المضافة يدويًا إلى البطاقات).

لماذا هنا وليس في المتصفح؟ المفتاح لا يغادر أسرار GitHub Actions أبدًا. الكلمات التي يمكن اختيارها تأتي حصرًا من نص الأخبار
المنشور، فنولّدها مسبقًا بعد نشر الدرس؛ ولا يصل إلى ElevenLabs أي نص من المتصفح.

القواعد (أي إخفاق = لا توليد):
  1) إعادة الاستخدام أولًا: كل تسجيل موجود في أي درس (أو بالبصمة نفسها في manifest) يُعاد دون استهلاك.
  2) الدرس أولًا: لا توليد إلا بعد اكتمال درس اليوم، ويُحسب ضمن السقف اليومي المشترك (4500) ويبقى احتياطي الدرس القادم.
  3) سقف الكلمات 600 حرف يوميًا، وفحص ElevenLabs قبل أي توليد (الدفع الزائد/الزيادة التلقائية معطّلان، والرصيد والحصة تكفي).
  4) الصوت والنموذج والإعدادات نفسها المستخدمة للدرس (ml.voices + tts.synthesize). لا صوت متصفح ولا مزوّد آخر.
  5) الحفظ الدائم: ملف لكل كلمة في audio/words/ مع فهرس audio/word-index.json، ولا تُولَّد الكلمة مرتين.
الأولوية: المفردات المفيدة أولًا، ثم الأسماء، ثم الكلمات الشائعة (لا تُستبعد نهائيًا)؛ والأحدث فالأقدم.
"""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_site_data as bsd  # noqa: E402
import daily_lesson as dl  # noqa: E402
import generate_audio as tts  # noqa: E402
import multilevel as ml  # noqa: E402
import news_lesson as nl  # noqa: E402

WORD_CAP = 600            # أحرف الكلمات الإضافية يوميًا
MIN_LESSON_RESERVE = 2400  # أقل حصة يومية يجب أن تبقى لدرس الغد بعد توليد الكلمات
MAX_WORD_LEN = 25
WORD_DIR = "audio/words"
INDEX_REL = "audio/word-index.json"
FRONT_CLEAN = (re.compile(r"^[^A-Za-zÀ-ÿ]+"), re.compile(r"[^A-Za-zÀ-ÿ'’-]+$"))  # مطابقة app.js تمامًا
VALID = re.compile(r"^[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ'’.-]*$")
COMMON = set("""a an the of to in on at for from by with and or but as is are was were be been being it its this that these those he she they
his her their them we you i our your not no has have had will would can could may might shall should do does did after before over under into
than then also about up out off per via vs who whom whose which what when where while if so such only more most other some any all new""".split())


def norm(text: str) -> str:
    return (text or "").strip().lower().replace("’", "'")


def base_of(key: str) -> str:
    return re.sub(r"'s$", "", key) if len(key) > 3 else key


def words_path() -> Path:
    return dl.ROOT / "audio" / "word-usage.json"


def index_path() -> Path:
    return dl.SITE / INDEX_REL


def view_of(lesson: dict) -> dict:
    return (lesson.get("levels") or {}).get(nl.LEVEL) or lesson


def story_text(story: dict) -> list[str]:
    """النصوص القابلة للاختيار في الواجهة: العنوان والملخص منفصلان (أو النص الكامل للدروس القديمة)."""
    if story.get("headline") and story.get("summary"):
        return [story["headline"], story["summary"]]
    return [story.get("en", "")]


def selectable(text: str) -> list[str]:
    """الكلمات كما يقدّمها زر الاختيار في الواجهة (بعد حذف علامات الترقيم من الطرفين)."""
    out = []
    for part in re.split(r"\s+", text.strip()):
        clean = FRONT_CLEAN[1].sub("", FRONT_CLEAN[0].sub("", part))
        if clean and VALID.match(clean) and len(clean) <= MAX_WORD_LEN:
            out.append(clean)
    return out


def personal_lessons() -> list[tuple[str, dict]]:
    cfg = json.loads(nl.ACTIVATION.read_text(encoding="utf-8")) if nl.ACTIVATION.exists() else {}
    start = cfg.get("activated", "2026-12-08")
    rows = []
    for p in sorted(dl.LESSONS_DIR.glob("20??-??-??.json")):
        d = dl.read_json(p, None)
        if d and p.stem >= start and not d.get("pending_audio") and bsd.is_live_key(p.stem, dl.LESSONS_DIR):
            rows.append((p.stem, d))
    return rows


def seed_index(manifest: dict) -> dict[str, str]:
    """تسجيلات موجودة فعلًا في أي درس (حتى الأرشيف) ← تُعاد دون استهلاك. المفتاح: الكلمة بأحرف صغيرة."""
    index: dict[str, str] = {}
    # دروس أُزيلت من الموقع بإعادة الضبط تبقى في backups/: تسجيلاتها الموجودة ما زالت تُعاد استعمالها (لا صرف مكرر)
    archived = sorted((dl.ROOT / "backups").glob("*/lessons/20??-??-??.json")) if (dl.ROOT / "backups").exists() else []
    for p in sorted(dl.LESSONS_DIR.glob("20??-??-??.json")) + archived:
        d = dl.read_json(p, None) or {}
        v = view_of(d)
        for w, rel in zip(v.get("words") or [], (v.get("audio") or {}).get("words") or []):
            if rel and (dl.SITE / rel).exists():
                index.setdefault(norm(w[0]), rel)
    for rel, meta in manifest.items():  # ملفات الكلمات المولّدة سابقًا (audio/words/...)
        if rel.startswith(WORD_DIR + "/") and (dl.SITE / rel).exists() and meta.get("text"):
            index.setdefault(norm(meta["text"]), rel)
    return index


def collect(lessons: list[tuple[str, dict]]) -> dict[str, dict]:
    """key(الأساس) ← {forms, surfaces, newest(تاريخ أحدث درس), first(ترتيب الظهور)}."""
    found: dict[str, dict] = {}
    order = 0
    for date, d in sorted(lessons, key=lambda x: x[0]):
        for story in view_of(d).get("stories") or []:
            for text in story_text(story):
                for tok in selectable(text):
                    surface = norm(tok)
                    base = base_of(surface)
                    form = tok.replace("’", "'")
                    if surface != base:
                        form = form[:-2]
                    e = found.setdefault(base, {"forms": [], "surfaces": set(), "newest": date, "first": order})
                    order += 1
                    e["forms"].append(form)
                    e["surfaces"].add(surface)
                    e["newest"] = max(e["newest"], date)
    return found


def speak_text(entry: dict) -> str:
    forms = entry["forms"]
    low = [f for f in forms if f == f.lower()]
    return (low or forms)[0]


def group_of(key: str, entry: dict) -> int:
    if key in COMMON:
        return 2
    return 1 if all(f[:1].isupper() for f in entry["forms"]) else 0   # 0 مفردات مفيدة، 1 أسماء، 2 شائعة


def build_index(found: dict[str, dict], index: dict[str, str]) -> dict[str, str]:
    """يضيف أسماء السطح (المملوكة 's) إلى ملف الأساس."""
    out = dict(index)
    for base, e in found.items():
        rel = out.get(base)
        if rel:
            for s in e["surfaces"]:
                out.setdefault(s, rel)
    return out


def slug(key: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", key.encode("ascii", "ignore").decode() or "x").strip("_") or "x"


def rel_for(key: str, taken: set[str]) -> str:
    base, n, rel = slug(key), 1, ""
    rel = f"{WORD_DIR}/{base}.mp3"
    while rel in taken:
        n += 1
        rel = f"{WORD_DIR}/{base}_{n}.mp3"
    return rel


def plan(found: dict[str, dict], index: dict[str, str], manifest: dict) -> list[dict]:
    voice, _, model = ml.voices()
    known = ml.existing_by_digest(manifest)
    todo = []
    for key, e in found.items():
        if key in index:
            continue
        text = speak_text(e)
        d = ml.digest_of(text, voice, model)
        if d in known:  # بصمة مطابقة (النص والصوت والنموذج): إعادة استخدام دون توليد
            index[key] = known[d]
            continue
        todo.append({"key": key, "text": text, "digest": d, "group": group_of(key, e), "newest": e["newest"], "first": e["first"]})
    todo.sort(key=lambda j: (j["group"], -int(j["newest"].replace("-", "")), j["first"]))
    return todo


def coverage(lessons: list[tuple[str, dict]], index: dict[str, str]) -> dict:
    rows, missing_all = {}, set()
    for date, d in lessons:
        keys = {norm(t) for s in view_of(d).get("stories") or [] for text in story_text(s) for t in selectable(text)}
        miss = sorted(k for k in keys if k not in index and base_of(k) not in index)
        rows[date] = {"words": len(keys), "covered": len(keys) - len(miss), "missing": miss}
        missing_all |= set(miss)
    return {"lessons": rows, "missing": sorted(missing_all)}


def write_index(index: dict[str, str]) -> None:
    voice, _, model = ml.voices()
    payload = {"voice_id": voice, "model_id": model, "words": dict(sorted(index.items()))}
    index_path().parent.mkdir(parents=True, exist_ok=True)
    index_path().write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def fetch_subscription(api_key: str) -> dict:
    return json.loads(tts.api_request("GET", "/user/subscription", api_key, timeout=30))


def safeguards(info: dict, needed: int) -> None:
    """الدفع الزائد والزيادة التلقائية معطّلان، والرصيد والحصة يكفيان، ويبقى لدرس الغد حصته. وإلا Stop."""
    if info.get("allowed_to_extend_character_limit") is True:
        raise nl.Critical("ElevenLabs يسمح بزيادة الحد تلقائيًا (allowed_to_extend_character_limit): لا توليد للكلمات.")
    nl.check_subscription(info, needed)
    after = {**info, "character_count": int(info["character_count"]) + needed}
    if nl.allowance(after) < MIN_LESSON_RESERVE:
        raise nl.Stop("توليد الكلمات سيُنقص حصة درس الغد عن الحد الأدنى؛ يُؤجَّل.")


def run(api_key: str, today: str | None = None, fetch=None, synth=None, dry_run: bool = False) -> dict:
    nl.check_not_expired()
    today = today or tts.local_date(dl.TIMEZONE)
    lessons = personal_lessons()
    manifest = dl.read_json(dl.AUDIO_MANIFEST, {})
    index = seed_index(manifest)
    found = collect(lessons)
    todo = plan(found, index, manifest)
    result = {"generated": 0, "chars": 0, "pending": len(todo), "skipped": ""}
    today_lesson = dl.read_json(dl.LESSONS_DIR / f"{today}.json", None)
    available = 0
    if not today_lesson or today_lesson.get("pending_audio"):
        result["skipped"] = "درس اليوم غير مكتمل: لا توليد للكلمات (الدرس أولًا)."
    else:
        usage = tts.load_usage(dl.USAGE_PATH)
        wu = tts.load_usage(words_path())
        available = max(0, min(WORD_CAP - int(wu.get(today, 0)), nl.DAILY_CAP - int(usage.get(today, 0))))
    chosen, total = [], 0
    for j in todo:
        if available and total + len(j["text"]) <= available:
            chosen.append(j)
            total += len(j["text"])
    if chosen and not dry_run:
        if not api_key:
            raise nl.Stop("لا يوجد مفتاح ElevenLabs.")
        info = fetch(api_key) if fetch else fetch_subscription(api_key)
        safeguards(info, total)
        voice, _, model = ml.voices()
        synth = synth or tts.synthesize
        taken = {m for m in manifest} | {r for r in index.values()}
        full = build_index(found, index)
        for j in chosen:
            rel = rel_for(j["key"], taken)
            taken.add(rel)
            audio = synth(j["text"], api_key, voice, model, "mp3_44100_128")
            (dl.SITE / rel).parent.mkdir(parents=True, exist_ok=True)
            (dl.SITE / rel).write_bytes(audio)
            manifest[rel] = {"sha256": j["digest"], "chars": len(j["text"]), "voice_id": voice, "model_id": model, "text": j["text"]}
            usage[today] = int(usage.get(today, 0)) + len(j["text"])
            wu[today] = int(wu.get(today, 0)) + len(j["text"])
            dl.write_json(dl.AUDIO_MANIFEST, manifest)   # حفظ فوري حتى لا يُعاد توليد ما نجح
            tts.save_usage(usage, dl.USAGE_PATH)
            tts.save_usage(wu, words_path())
            index[j["key"]] = rel
            full = build_index(found, index)
            write_index(full)
            result["generated"] += 1
            result["chars"] += len(j["text"])
        result["pending"] = len(todo) - result["generated"]
    final = build_index(found, index)
    if not dry_run:
        write_index(final)
    result["coverage"] = coverage(lessons, final)
    result["available_today"] = available
    return result


def summary_lines(res: dict) -> list[str]:
    cov = res["coverage"]
    lines = [f"وُلّد {res['generated']} تسجيل كلمة ({res['chars']} حرفًا)؛ المتبقي للتوليد لاحقًا: {res['pending']}."]
    if res.get("skipped"):
        lines.append(res["skipped"])
    for date, r in cov["lessons"].items():
        lines.append(f"{date}: {r['covered']}/{r['words']} كلمة لها تسجيل")
    if cov["missing"]:
        lines.append("بلا تسجيل بعد: " + ", ".join(cov["missing"][:40]) + (" …" if len(cov["missing"]) > 40 else ""))
    return lines


def main(argv: list[str]) -> int:
    dry = "--dry-run" in argv or "--report" in argv
    try:
        res = run(os.environ.get("ELEVENLABS_API_KEY", "").strip(), dry_run=dry)
    except nl.Expired as e:
        print(f"::notice title=انتهت المدة::{e}")
        return 0
    except nl.Critical as e:  # خطر مالي حقيقي: بلاغ فوري وحيد (لا يتكرر)
        import notify_failure as nf
        nf.alert_critical("financial", str(e))
        print(f"::error title=خطر مالي::{e}")
        dl.summary(f"🚨 كلمات: {e}")
        return 0
    except nl.Stop as e:  # إيقاف آمن لخطوة اختيارية: لا يفشل التشغيل ولا يُفتح بلاغ
        print(f"::notice title=كلمات: إيقاف آمن::{e}")
        dl.summary(f"⛔ كلمات: {e}")
        return 0
    for line in summary_lines(res):
        print(line)
    dl.summary("\n".join("- " + x for x in summary_lines(res)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
