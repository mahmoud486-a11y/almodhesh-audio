"""اختبار جدوى (قراءة فقط، لا ينشر شيئًا ولا يستخدم أي مفتاح): نموذج مفتوح يعمل محليًا على خادم GitHub نفسه كبديل مستقل عن أي مزوّد."""
import json, sys, time, urllib.request, re
sys.path.insert(0, "scripts")
import news_daily as nd

MODEL = sys.argv[1]
def ask(prompt, fmt=True):
    body = json.dumps({"model": MODEL, "prompt": prompt, "stream": False, "format": "json" if fmt else "", "options": {"temperature": 0.2, "num_ctx": 4096}}).encode()
    t = time.time()
    r = json.load(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:11434/api/generate", data=body), timeout=900))
    return r["response"], time.time() - t, r.get("eval_count", 0)

t0 = time.time()
items = nd.fetch_rss()
cands = nd.candidates(items)
print(f"RSS ok: {len(items)} items, {len(cands)} candidates, {time.time()-t0:.1f}s", flush=True)
picked = [c for c in cands if not c["video"]][:5]
stories, total_tokens, total_time = [], 0, 0
for n, c in enumerate(picked, 1):
    p = f"""You prepare an English-learning lesson (CEFR B1-B2) from this news item.
SOURCE: {c['title']} — {c['desc']}
Write: "headline": own short neutral headline, 4-12 words, sentence case (only first word and proper names capitalized), do not copy the source title.
"summary": TWO clear sentences using ONLY facts stated in the SOURCE; write every name exactly as in the SOURCE; never add names, numbers, places or claims.
"headline_ar" and "summary_ar": accurate, natural Modern Standard Arabic news style, faithful to the English.
"topic_ar": 2-3 word Arabic label.
Return JSON only: {{"headline":"","summary":"","headline_ar":"","summary_ar":"","topic_ar":""}}"""
    txt, dt, toks = ask(p)
    total_time += dt; total_tokens += toks
    try:
        d = json.loads(txt)
    except Exception:
        d = {"_raw": txt[:300]}
    d["news_ids"] = [c["id"]]
    stories.append(d)
    print(f"\n--- story {n} ({dt:.0f}s, {toks} tokens, {toks/max(dt,1):.1f} tok/s)\nSOURCE: {c['title']} — {c['desc']}\n{json.dumps(d, ensure_ascii=False, indent=1)}", flush=True)
# فحص القصص بنفس قواعد الإنتاج (الأسماء والأرقام والطول والعناوين) دون الكلمات/القاموس
data = {"stories": stories, "words": [], "glossary": {}, "exercises": []}
errs = [e for e in nd.validate(data, cands, None, False, count=5) if e.startswith("story")]
print(f"\n=== production story-level validation on local model output: {len(errs)} errors")
for e in errs: print("  ", e)
print(f"=== total generation: {total_time:.0f}s for {total_tokens} tokens")
# كلمتان بمثال وترجمة
for w in ("deadline", "negotiate"):
    txt, dt, toks = ask(f'Word: "{w}". Return JSON {{"ar":"short Arabic meaning","example_en":"one natural American English example sentence, 6-14 words","example_ar":"accurate Arabic translation of that sentence"}}')
    print(w, dt, txt)
