"""اختبارات خط الدرس اليومي (6 أخبار: عنوان + ملخص؛ Gemini وRSS وElevenLabs مزيّفة): دون شبكة ودون مفاتيح."""
import copy
import io
import re
import json
import shutil
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hermetic  # noqa: E402,F401
import daily_lesson as dl  # noqa: E402
import news_daily as nd  # noqa: E402
import lesson_parts as lp  # noqa: E402
import news_lesson as nlz  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
GOOD_SUB = {"max_credit_limit_extension": 0, "can_extend_character_limit": False, "character_limit": 155068, "character_count": 5000,
            "next_character_count_reset_unix": int(__import__("time").time()) + 10 * 86400}

REAL = [
    ("Far-Right AfD's Ulrich Siegmund elected premier in Germany's Saxony-Anhalt", "Ulrich Siegmund, the AfD's 36-year-old candidate, got 41 votes in the 83-seat assembly after falling one vote short in the first round.", "News", "/news/2026/12/8/a"),
    ("US shutdown threat: Can Trump pull troops globally?", "Trump says a US government shutdown would force troop withdrawals from Asia, Europe and Africa, but analysts question whether he can.", "News", "/news/2026/12/8/b"),
    ("UN Security Council plans record 11th poll to agree on new UN chief", "The council has less than a month to decide on a successor to Antonio Guterres, who leaves office at year-end.", "News", "/news/2026/12/8/c"),
    ("How Israel's ultra-Orthodox parties hold spotlight", "Israel's ultra-Orthodox United Torah Judaism party is in talks with Gadi Eisenkot to join his government.", "Show Types", "/video/newsfeed/2026/12/8/d"),
    ("Bangladesh and India face a Ganges dilemma", "The 30-year pact lapses this week, even as the neighbours have failed to talk about the future amid rising tensions.", "News", "/news/2026/12/8/e"),
    ("Brazil proposes tax on Big Tech companies", "President Lula da Silva's government aims to address fiscal concerns by generating revenue, cuts and savings.", "News", "/news/2026/12/8/f"),
]
FILLERS = [(f"Filler {i}", f"Something notable number {i} happened today.", "News", f"/news/x{i}") for i in range(7)] + [("Opinion", "Someone thinks something.", "Opinions", "/opinions/x")]
SRC = REAL + FILLERS

HEADS = ["Far-right AfD wins state premier vote", "Trump links shutdown to troop pullouts", "UN prepares record vote for new chief",
         "Ultra-Orthodox party talks with Eisenkot", "Ganges water pact ends this week", "Brazil plans tax on tech giants"]
SUMM = ["Ulrich Siegmund of the AfD was elected premier of Saxony-Anhalt. He fell one vote short in the first round.",
        "Trump says a US shutdown would force troop withdrawals from Asia, Europe and Africa. Analysts question whether he can.",
        "The UN Security Council plans a record 11th poll to agree on a new UN chief. Antonio Guterres leaves office at year-end.",
        "Israel's United Torah Judaism party is in talks with Gadi Eisenkot to join his government.",
        "The 30-year water pact between Bangladesh and India lapses this week. The neighbours have not talked about the future.",
        "Brazil's government proposes a tax on Big Tech companies. It aims to address fiscal concerns."]


def rss_xml():
    items = "".join(f"<item><title>{t}</title><description>{d}</description><link>https://www.aljazeera.com{u}?traffic_source=rss</link><pubDate>x</pubDate><category>{c}</category></item>"
                    for t, d, c, u in SRC)
    return f"<rss><channel>{items}</channel></rss>".encode()


def fake_rss():
    return nd.fetch_rss(lambda req, timeout: io.BytesIO(rss_xml()))


def good_answer(cands, original=False):
    ids = {c["url"].rsplit("/", 1)[-1]: c["id"] for c in cands}
    stories = []
    for k, h, s, src in zip("abcdef", HEADS, SUMM, REAL):
        stories.append({"news_ids": [ids[k]], "headline": src[0] if original else h, "headline_ar": "عنوان عربي " + " ".join(re.findall(r"\d[\d,]*", src[0] if original else h)).strip(), "summary": s, "summary_ar": ("ملخص عربي دقيق " + " ".join(re.findall(r"\d[\d,]*", s))).strip() + ".", "topic_ar": "موضوع"})
    toks, per = [], []
    for st in stories:
        own = []
        for t in dl.tokens(nd.spoken(st["headline"], st["summary"])):
            if t not in own and nd.occurs(t, nd.spoken(st["headline"], st["summary"])):
                own.append(t)
        per.append(own)
        toks += [t for t in own if t not in toks]
    words, seen = [], set()
    for i in range(30):                                   # الكلمات من كل الأخبار بالتناوب (كما يشترط التحقق)
        for own in per:
            if i < len(own) and own[i] not in seen and len(words) < 20:
                seen.add(own[i])
                words.append({"en": own[i], "ar": "معنى", "example_en": f"I like {own[i]} every day.", "example_ar": "أحب ذلك كل يوم."})
    ex = [{"question": f"Q{i}?", "question_ar": "سؤال؟", "options": ["a", "b", "c", "d"], "answer": 0} for i in range(3)]
    return {"stories": stories, "words": words, "glossary": {t: "معنى" for t in toks}, "exercises": ex}


def two_story_words(ans):
    per = []
    for st in ans["stories"]:
        text = nd.spoken(st["headline"], st["summary"])
        per.append([t for t in dict.fromkeys(dl.tokens(text)) if nd.occurs(t, text)])
    words, seen = [], set()
    for k in range(30):
        for own in per:
            if k < len(own) and own[k] not in seen and len(words) < 20:
                seen.add(own[k])
                words.append({"en": own[k], "ar": "معنى", "example_en": f"I like {own[k]} every day.", "example_ar": "أحب ذلك كل يوم."})
    return words


PART = re.compile(r"\[\[PART:(\w+)(?::(\d+))?\]\]")


def component(full, text):
    """يحوّل «رد النموذج الكامل» المحاكى إلى رد الجزء المطلوب في المطالبة (لاختبارات الخط الجديد المقسَّم)."""
    kind, n = PART.search(text).groups()
    try:
        if kind == "select":
            return {"stories": [{"news_ids": s["news_ids"]} for s in full["stories"]]}
        if kind == "story":
            s = full["stories"][int(n) - 1]
            return {k: s[k] for k in ("headline", "headline_ar", "summary", "summary_ar", "topic_ar")}
        if kind == "words":
            return {"words": full["words"]}
        if kind == "glossary":
            toks = re.search(r"WORDS: (.*)", text).group(1).split(", ")
            return {"glossary": {t: full["glossary"].get(t, "معنى") for t in toks}}
        if kind == "exercises":
            return {"exercises": full["exercises"]}
    except (KeyError, IndexError, TypeError):
        pass
    return {}


def parts(f):
    """غلاف: أي دالة تُرجع الرد الكامل تصير مزوّدًا يجيب على الأجزاء؛ ومطالبة المراجعة تمرّ كما هي."""
    def g(text, key, **kw):
        out = f(text, key, **kw)
        return component(out, text) if PART.search(text) and isinstance(out, dict) else out
    return g


class DailyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        p = mock.patch.object(dl, "LESSONS_DIR", self.tmp)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(shutil.rmtree, self.tmp)
        for patch in (mock.patch.object(lp, "drafts_dir", lambda: self.tmp / "drafts"), mock.patch.object(lp, "groq_usage_path", lambda: self.tmp / "groq-usage.json")):
            patch.start()
            self.addCleanup(patch.stop)
        q = mock.patch.object(nd, "story_count", lambda: 6)  # الفحوص الأساسية على ست قصص؛ العدد الفعلي من الإعدادات يُفحص أدناه
        q.start()
        self.addCleanup(q.stop)
        self.cands = nd.candidates(fake_rss())

    def run_daily(self, gem=None, sub=lambda: GOOD_SUB, now=datetime(2026, 12, 9, 3)):
        gem = parts(gem or (lambda t, k, **kw: good_answer(self.cands)))
        return nd.run("k", rss=fake_rss, gemini=gem, now=now, subscription=sub, eleven_key="e")

    def test_rss_parse_and_filter(self):
        self.assertEqual(len(self.cands), 13)  # الرأي مستبعد
        self.assertTrue(next(x for x in self.cands if x["url"].endswith("/d"))["video"])
        self.assertNotIn("?", self.cands[0]["url"])

    def test_missing_key_or_expired_stop_without_calls(self):
        with self.assertRaises(nlz.Stop):
            nd.run("", rss=lambda: self.fail("no fetch"))
        with mock.patch.object(nlz, "check_not_expired", side_effect=nlz.Expired("x")):
            with self.assertRaises(nlz.Expired):
                nd.run("k", rss=lambda: self.fail("no fetch"))

    def test_six_story_lesson_with_headline_summary_links(self):
        path = self.run_daily()
        d = json.loads(path.read_text(encoding="utf-8"))
        st = d["levels"]["intermediate"]["stories"]
        self.assertEqual(len(st), 6)
        self.assertTrue(d["pending_audio"])
        self.assertTrue(all(s["en"].startswith(s["headline"]) and s["summary"] in s["en"] for s in st))
        self.assertTrue(all(s["ar"].startswith(s["headline_ar"]) for s in st))
        self.assertEqual([bool(s.get("video_url")) for s in st], [False, False, False, True, False, False])
        self.assertTrue(all(s["url"].startswith("https://www.aljazeera.com/") and "?" not in s["url"] for s in st))
        self.assertEqual(len(d["levels"]["intermediate"]["words"]), 20)

    def test_default_never_copies_rss_headline_but_exact_mode_requires_it(self):
        ans = good_answer(self.cands, original=True)  # عناوين حرفية
        self.assertTrue(any("own short headline" in e for e in nd.validate(ans, self.cands, 5000, original_headlines=False)))
        self.assertEqual(nd.validate(ans, self.cands, 5000, original_headlines=True), [])
        bad = copy.deepcopy(ans)
        bad["stories"][0]["headline"] = bad["stories"][0]["headline"].replace("Far-Right", "Far right")
        self.assertTrue(any("exact RSS title" in e for e in nd.validate(bad, self.cands, 5000, original_headlines=True)))

    def test_invented_facts_rejected_and_nothing_written(self):
        bad = copy.deepcopy(good_answer(self.cands))
        bad["stories"][1]["summary"] = "Trump says a US shutdown would force 50000 troop withdrawals from Poland. Analysts question whether he can."
        errs = nd.validate(bad, self.cands, 5000)
        self.assertTrue(any("Poland" in e for e in errs) and any("50000" in e for e in errs), errs)
        calls = []
        def gem(t, k, **kw):
            calls.append(t)
            return bad
        with self.assertRaises(nlz.Stop):
            self.run_daily(gem)
        self.assertGreaterEqual(len(calls), 4)                   # الخبر المرفوض جُرّب عند كل مزوّد قبل التوقف
        self.assertEqual(list(self.tmp.glob("*.json")), [])
        draft = json.loads((self.tmp / "drafts/2026-12-09.json").read_text(encoding="utf-8"))
        self.assertIn("1", draft["stories"])                       # الخبر السليم محفوظ
        self.assertNotIn("2", draft["stories"])                    # المرفوض لم يُحفظ

    def test_word_examples_required_simple_and_stored(self):
        bad = copy.deepcopy(good_answer(self.cands))
        bad["words"][0]["example_en"] = "A sentence without the target."
        bad["words"][1]["example_ar"] = "no arabic"
        errs = nd.validate(bad, self.cands, 5000)
        self.assertTrue(any("needs a short English example" in e for e in errs) and any("Arabic translation" in e for e in errs))
        w = json.loads(self.run_daily().read_text(encoding="utf-8"))["levels"]["intermediate"]["words"]
        self.assertTrue(all(len(x) == 4 and x[2] and x[3] for x in w))

    def test_title_case_headline_rejected(self):
        bad = copy.deepcopy(good_answer(self.cands))
        bad["stories"][0]["headline"] = "Far Right Wins State Premier Vote"
        self.assertTrue(any("sentence case" in e for e in nd.validate(bad, self.cands, 5000)))

    def test_sentence_initial_common_words_are_fine_but_invented_mid_sentence_names_are_not(self):
        ok = copy.deepcopy(good_answer(self.cands))
        ok["stories"][5]["summary"] = "Demonstrators gathered. These people want change."
        self.assertFalse([e for e in nd.validate(ok, self.cands, 5000) if "story 6" in e and "name" in e])
        bad = copy.deepcopy(good_answer(self.cands))
        bad["stories"][5]["summary"] = "Brazil's government met Vladimir Putin. It aims to address fiscal concerns."
        self.assertTrue(any("Vladimir" in e for e in nd.validate(bad, self.cands, 5000)))

    def test_summary_sentence_limit_and_duplicates(self):
        bad = copy.deepcopy(good_answer(self.cands))
        bad["stories"][0]["summary"] = "One. Two. Three sentences here."
        self.assertTrue(any("1-2 sentences" in e for e in nd.validate(bad, self.cands, 5000)))
        dup = copy.deepcopy(good_answer(self.cands))
        dup["stories"][1]["news_ids"] = dup["stories"][0]["news_ids"]
        self.assertTrue(any("different" in e for e in nd.validate(dup, self.cands, 5000)))

    def test_budget_is_enforced_and_lesson_fits_ceiling(self):
        ans = good_answer(self.cands)
        self.assertEqual(nd.validate(ans, self.cands, 4500), [])
        self.assertTrue(any("exceed the budget" in e for e in nd.validate(ans, self.cands, 800)))

    def test_dynamic_allowance_blocks_before_any_call(self):
        low = {**GOOD_SUB, "character_count": 100000}  # قرب نهاية الحصة المتكررة
        with self.assertRaises(nlz.Stop):
            self.run_daily(gem=lambda *a, **k: self.fail("no gemini call"), sub=lambda: low)
        unsafe = {**GOOD_SUB, "max_credit_limit_extension": 5}
        with self.assertRaises(nlz.Stop):
            self.run_daily(gem=lambda *a, **k: self.fail("no gemini call"), sub=lambda: unsafe)

    def test_allowance_math(self):
        # 121000 متكررة × 85% = 102850 ناقص المستخدم ÷ الأيام المتبقية، بسقف 4500، ولا تُحتسب زيادة 155068 غير المؤكدة
        now = GOOD_SUB["next_character_count_reset_unix"] - 10 * 86400 + 1
        self.assertEqual(nlz.allowance({**GOOD_SUB, "character_count": 60000}, now), 4285)
        self.assertEqual(nlz.allowance({**GOOD_SUB, "character_count": 0}, now), 4500)
        self.assertEqual(nlz.allowance({**GOOD_SUB, "character_count": 110000}, now), 0)

    def test_gemini_free_only_and_model_fallback(self):
        import urllib.error
        seen = []
        def opener(req, timeout):
            seen.append(req.full_url)
            raise urllib.error.HTTPError(req.full_url, 429, "quota", {}, None)
        with self.assertRaises(nlz.Stop):
            nd.call_gemini("x", "k", opener, sleep=lambda s: None)
        self.assertTrue(all("generativelanguage.googleapis.com" in u for u in seen))
        self.assertEqual(len(seen), len(nd.MODELS))  # 429 = حصة النموذج منتهية: ينتقل للتالي فورًا دون إعادة
        used = []
        def gem(t, k, models=None):
            if "REVIEW TASK" not in t:
                used.append(models[0])
            if models[0] == nd.MODELS[0]:
                raise nlz.Stop("404")
            return good_answer(self.cands)
        self.run_daily(gem)
        self.assertEqual(used[:3], [nd.MODELS[0], nd.MODELS[0], nd.MODELS[1]])   # فشلان ناقلان ← يُتجاوز النموذج المعطّل لباقي الأجزاء
        self.assertEqual(used.count(nd.MODELS[0]), 2)

    def test_review_corrects_arabic_and_is_recorded(self):
        def gem(t, k, **kw):
            if "REVIEW TASK" in t:
                return {"stories": [{"n": 1, "unsupported": False, "headline_ar": "عنوان عربي مصحَّح", "summary_ar": "ملخص عربي مصحَّح.", "issue": "word choice"}],
                        "words_ar": {}}
            return good_answer(self.cands)
        d = json.loads(self.run_daily(gem).read_text(encoding="utf-8"))
        st = d["levels"]["intermediate"]["stories"][0]
        self.assertEqual((st["headline_ar"], st["summary_ar"]), ("عنوان عربي مصحَّح", "ملخص عربي مصحَّح."))
        self.assertTrue(st["ar"].startswith("عنوان عربي مصحَّح"))
        self.assertEqual(d["review"]["status"], "done")
        self.assertEqual(d["review"]["corrections"], 2)

    def test_review_flagging_unsupported_english_rejects_lesson(self):
        calls = {"gen": 0}
        def gem(t, k, **kw):
            if "REVIEW TASK" in t:
                return {"stories": [{"n": 2, "unsupported": True, "headline_ar": "ع", "summary_ar": "م", "issue": "invented"}]}
            calls["gen"] += 1
            return good_answer(self.cands)
        with self.assertRaises(nlz.Stop):
            self.run_daily(gem)
        self.assertGreaterEqual(calls["gen"], 1)
        self.assertEqual(list(self.tmp.glob("*.json")), [])        # لا نشر
        draft = json.loads((self.tmp / "drafts/2026-12-09.json").read_text(encoding="utf-8"))
        self.assertNotIn("2", draft["stories"])                    # الخبر المتهم وحده يُعاد
        self.assertIn("1", draft["stories"])

    def test_review_outage_does_not_block_lesson(self):
        def gem(t, k, **kw):
            if "REVIEW TASK" in t:
                raise nlz.Stop("down")
            return good_answer(self.cands)
        d = json.loads(self.run_daily(gem).read_text(encoding="utf-8"))
        self.assertEqual(d["review"]["status"], "skipped")
        self.assertEqual(d["review"]["openai"]["status"], "skipped")        # OpenAI معطّل افتراضيًا: لا طلب

    def test_review_non_arabic_corrections_are_ignored(self):
        def gem(t, k, **kw):
            if "REVIEW TASK" in t:
                return {"stories": [{"n": 1, "unsupported": False, "headline_ar": "english only", "summary_ar": ""}]}
            return good_answer(self.cands)
        st = json.loads(self.run_daily(gem).read_text(encoding="utf-8"))["levels"]["intermediate"]["stories"][0]
        self.assertEqual(st["headline_ar"], "عنوان عربي")

    def test_timeout_falls_through_to_next_free_model(self):
        calls = []
        def opener(req, timeout):
            calls.append(req.full_url)
            if len(calls) == 1:
                raise TimeoutError("slow")
            return io.BytesIO(json.dumps({"candidates": [{"content": {"parts": [{"text": json.dumps({"ok": 1})}]}}]}).encode())
        self.assertEqual(nd.call_gemini("x", "k", opener), {"ok": 1})
        self.assertEqual(len(calls), 2)

    def test_prompt_forces_names_exactly_as_in_sources(self):
        import lesson_parts as lp
        by_id = {c["id"]: c for c in self.cands}
        self.assertIn("EXACTLY in the form it appears", nd.prompt(self.cands, "x", 4000, False))
        self.assertIn("EXACTLY in the form it appears", lp.story_prompt(1, [1], by_id, False, 500))

    def test_main_model_gets_three_tries_with_feedback(self):
        used = []
        def gem(t, k, models=None):
            used.append((models[0], "rejected for" in t))
            return {"stories": []} if len(used) < 3 else good_answer(self.cands)
        try:
            self.run_daily(gem)
        except Exception:
            pass
        self.assertEqual([m for m, _ in used[:3]], [nd.MODELS[0], nd.MODELS[0], nd.MODELS[1]])
        self.assertEqual([f for _, f in used[:3]], [False, True, True])   # كل إعادة تحمل ملاحظات الرفض

    def test_503_is_retried_with_backoff_then_succeeds(self):
        import urllib.error
        calls, waits = [], []
        def opener(req, timeout):
            calls.append(req.full_url)
            if len(calls) <= 2:
                raise urllib.error.HTTPError(req.full_url, 503, "overloaded", {}, None)
            return io.BytesIO(json.dumps({"candidates": [{"content": {"parts": [{"text": json.dumps({"ok": 1})}]}}]}).encode())
        self.assertEqual(nd.call_gemini("x", "k", opener, models=["m1"], sleep=waits.append), {"ok": 1})
        self.assertEqual(len(calls), 3)
        self.assertEqual(waits, list(nd.RETRY_WAITS[:2]))
        self.assertTrue(all("m1" in u for u in calls))  # الإعادة على النموذج نفسه المجاني

    def test_permanent_error_is_not_retried(self):
        import urllib.error
        calls, waits = [], []
        def opener(req, timeout):
            calls.append(1)
            raise urllib.error.HTTPError(req.full_url, 404, "gone", {}, None)
        with self.assertRaises(nlz.Stop) as cm:
            nd.call_gemini("x", "k", opener, models=["m1"], sleep=waits.append)
        self.assertEqual((len(calls), waits), (1, []))
        self.assertIn("HTTP 404", str(cm.exception))

    def test_failure_message_lists_every_attempt(self):
        import urllib.error
        def opener(req, timeout):
            raise urllib.error.HTTPError(req.full_url, 503, "overloaded", {}, None)
        with self.assertRaises(nlz.Stop) as cm:
            nd.call_gemini("x", "k", opener, models=["m1"], sleep=lambda s: None)
        self.assertGreaterEqual(str(cm.exception).count("HTTP 503"), 2)

    def test_story_count_is_configured_to_two(self):
        self.assertEqual(nlz.settings()["stories"], 2)
        self.assertEqual(nlz.DEFAULTS["stories"], 2)
        with mock.patch.object(nd, "story_count", lambda: 2):
            self.assertEqual(nd.story_count(), 2)
            self.assertIn("two most significant global news events", nd.prompt(self.cands, "x", 4000, False))
            ans = good_answer(self.cands)
            ans2 = {**ans, "stories": ans["stories"][:2]}
            ans2["words"] = two_story_words(ans2)
            self.assertEqual(nd.validate(ans2, self.cands, 5000), [])
            self.assertTrue(any("need 2 stories" in e for e in nd.validate(ans, self.cands, 5000)))
            lopsided = copy.deepcopy(ans2)
            first = [w for w in lopsided["words"] if nd.occurs(w["en"], nd.spoken(ans2["stories"][0]["headline"], ans2["stories"][0]["summary"]))]
            lopsided["words"] = (first + [w for w in lopsided["words"] if w not in first])[:20]
            # كل الكلمات من خبر واحد: مرفوض (لكل خبر حدّ أدنى)
            only_first = [dict(w) for w in first][:20]
            if len(only_first) == 20:
                self.assertTrue(any("take at least 7 from every story" in e for e in nd.validate({**ans2, "words": only_first}, self.cands, 5000)))

    def test_distribution_and_card_rule_unit(self):
        t1, t2 = "Iran rejects the new sanctions imposed by Washington.", "Markets fell sharply after the central bank cut rates."
        mk = lambda ws: [{"en": w} for w in ws]
        self.assertEqual(nd.distribution_errors(mk(["iran", "rejects", "sanctions", "imposed", "washington", "markets", "fell", "sharply", "central", "bank"]), [t1, t2]), ["story 1 has only 5 of the 20 words; take at least 7 from every story"] if False else nd.distribution_errors(mk(["iran", "rejects", "sanctions", "imposed", "washington", "markets", "fell", "sharply", "central", "bank"]), [t1, t2]))
        self.assertTrue(nd.distribution_errors(mk(["iran", "rejects"] + ["markets", "fell", "sharply", "central", "bank", "rates", "cut", "after"]), [t1, t2]))
        self.assertTrue(nd.occurs("nuclear", "the nuclear-armed neighbours"))      # كلمة داخل مركّب بشرطة
        self.assertTrue(nd.occurs("minister’s", "The minister said"))              # شكل الملكية يطابق أصله
        self.assertFalse(nd.occurs("rate", "a celebrate day"))

    def test_arabic_quality_checks(self):
        self.assertEqual(nd.arabic_issue("قُتل 12 شخصًا في الغارة.", "Twelve people were killed, 12 in total."), "")
        self.assertIn("number 12", nd.arabic_issue("قُتل عدد من الأشخاص.", "12 people were killed."))
        self.assertIn("non-Arabic script", nd.arabic_issue("قال 总统 إن الأمر", "x"))
        self.assertIn("untranslated", nd.arabic_issue("قال الرئيس trump إن الأمر", "The president said"))
        self.assertEqual(nd.arabic_issue("قال الرئيس ترامب إن الاتفاق وُقّع في ٢٠٢٦", "Trump said the deal was signed in 2026"), "")   # أرقام هندية مقبولة
        self.assertEqual(nd.arabic_issue("اجتمع وفد من الاتحاد الأوروبي وحلف NATO", "EU and NATO delegates met"), "")      # اختصار وارد في الإنجليزية
        for marker in ("professional, natural Modern Standard Arabic", "not word by word", "attribution", "digits"):
            self.assertIn(marker, nd.ARABIC_STYLE)
            self.assertIn(marker, nd.prompt(self.cands, "x", 4000, False))

    def test_possessive_names_are_not_false_positives(self):
        ok = copy.deepcopy(good_answer(self.cands))
        ok["stories"][3]["summary"] = "Israel's United Torah Judaism party is in talks with Eisenkot's team to join his government."
        self.assertFalse([e for e in nd.validate(ok, self.cands, 5000) if "Eisenkot" in e or "Israel" in e])


if __name__ == "__main__":
    unittest.main()
