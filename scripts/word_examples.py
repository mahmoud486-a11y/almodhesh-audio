"""إضافة جملة مثال بسيطة (إنجليزي + عربي) لكلمات دروس موجودة، بـGemini المجاني فقط (بلا صوت ولا ElevenLabs ولا Claude).
يضيف عنصرين إلى كل كلمة: [en, ar, example_en, example_ar]. لا يغيّر شيئًا آخر في الدرس."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import daily_lesson as dl  # noqa: E402
import news_daily as nd  # noqa: E402
import news_lesson as nl  # noqa: E402


def prompt(words: list[list[str]]) -> str:
    rows = "\n".join(f"{w[0]} = {w[1]}" for w in words)
    return f"""For each English vocabulary word below (with its Arabic meaning) write ONE very simple everyday English sentence
(max 10 words, A2 level, about daily life, NOT about news or real people/places) that uses this exact word, plus its natural, correct Arabic translation.
{rows}
Return JSON only: {{"examples":[{{"en":"the word exactly as given","example_en":"...","example_ar":"..."}}]}}"""


def add_examples(path: Path, api_key: str, gemini=nd.call_gemini) -> int:
    lesson = dl.read_json(path, None)
    view = lesson["levels"][nl.LEVEL] if "levels" in lesson else lesson
    words = view["words"]
    if all(len(w) >= 4 and w[2] and w[3] for w in words):
        return 0
    errs: list[str] = []
    for model in nd.MODELS:
        try:
            data = gemini(prompt(words), api_key, models=[model])
        except nl.Stop as e:
            errs.append(str(e))
            continue
        by = {e.get("en", "").strip().lower(): e for e in data.get("examples", []) if isinstance(e, dict)}
        bad = [w[0] for w in words if nd.example_errors({"en": w[0], **{k: by.get(w[0], {}).get(k, "") for k in ("example_en", "example_ar")}})]
        if bad:
            errs.append(f"{model}: invalid examples for {', '.join(bad)[:120]}")
            continue
        new = [[w[0], w[1], by[w[0]]["example_en"].strip(), by[w[0]]["example_ar"].strip()] for w in words]
        view["words"] = new
        if "levels" in lesson:
            lesson["words"] = new  # الحقل العلوي مرآة للمستوى الوحيد
        dl.write_json(path, lesson)
        return len(new)
    raise nl.Stop("تعذّر توليد أمثلة الكلمات: " + " || ".join(errs)[:500])


def main(argv: list[str]) -> int:
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        print("::error::GEMINI_API_KEY غير موجود")
        return 2
    total = 0
    for k in argv[1:]:
        path = dl.LESSONS_DIR / f"{k}.json"
        try:
            n = add_examples(path, key)
        except nl.Stop as e:
            print(f"::error title=أمثلة الكلمات {k}::{e}")
            return 2
        print(f"{k}: {n} مثالًا")
        total += n
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
