"""المراجع النهائي OpenAI: الحماية المالية الدائمة، نقاط الحفظ، الرجوع التلقائي إلى Gemini/Groq، وعدم تسريب المفتاح."""
import copy
import io
import json
import shutil
import sys
import tempfile
import unittest
import urllib.error
from datetime import datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import daily_lesson as dl  # noqa: E402
import news_daily as nd  # noqa: E402
import news_lesson as nlz  # noqa: E402
import openai_review as orv  # noqa: E402
import test_lesson_parts as tlp  # noqa: E402
import test_news_daily as tnd  # noqa: E402

KEY = "sk-" + "proj-TESTSECRET" + "_do_not_leak_1234567890"     # مجزَّأ كي لا يطابق فاحص الأسرار
CFG = {**json.loads((ROOT / "config/openai_review.json").read_text(encoding="utf-8")), "enabled": True}


def response(corrections, inp=5000, out=800, status="completed", tier="default", cached=0, reasoning=300, text=None):
    body = text if text is not None else json.dumps({"corrections": corrections}, ensure_ascii=False)
    return {"id": "resp_1", "model": "gpt-6.2-sol", "status": status, "service_tier": tier,
            "output": [{"type": "reasoning", "summary": []}, {"type": "message", "content": [{"type": "output_text", "text": body}]}],
            "usage": {"input_tokens": inp, "output_tokens": out, "input_tokens_details": {"cached_tokens": cached},
                      "output_tokens_details": {"reasoning_tokens": reasoning}}}


class FakeHTTP:
    def __init__(self, result):
        self.result, self.calls, self.seen = result, 0, []

    def __call__(self, req, timeout=0):
        self.calls += 1
        self.seen.append((req.full_url, dict(req.header_items()), json.loads(req.data.decode("utf-8"))))
        if isinstance(self.result, Exception):
            raise self.result
        return io.BytesIO(json.dumps(self.result).encode("utf-8"))


def http_error(code, msg):
    return urllib.error.HTTPError("https://api.openai.com/v1/responses", code, "x", {}, io.BytesIO(json.dumps({"error": {"message": msg}}).encode()))


class Base(unittest.TestCase):
    def setUp(self):
        self.pt = tlp.PartsTests("run_daily")
        self.pt.setUp()
        self.addCleanup(self.pt.doCleanups)
        self.tmp, self.cands = self.pt.tmp, self.pt.cands
        self.data = copy.deepcopy(self.pt.full)
        self.saved = []
        self.cps = []
        self.draft = {"day": "2027-01-05", "version": 1}
        self.validate = lambda d: nd.validate(d, self.cands, 5000, False)

    def go(self, opener, cfg=None, key=KEY, data=None, day="2027-01-05", checkpoint=None):
        return orv.review(data or self.data, self.cands, day, self.validate, self.draft, lambda d: self.saved.append(1),
                          checkpoint or (lambda m: self.cps.append(m) or True), key=key, opener=opener, cfg=cfg or CFG)


class PricingAndBudgetTests(Base):
    def test_config_pricing_matches_official_verified_rates_and_caps(self):
        cfg = orv.config()
        self.assertEqual(cfg["model"], "gpt-6.2-sol")
        self.assertEqual(cfg["endpoint"], "https://api.openai.com/v1/responses")
        self.assertEqual((cfg["pricing"]["input"], cfg["pricing"]["cached_input"], cfg["pricing"]["output"]), (2.00, 0.10, 10.00))
        self.assertEqual((cfg["monthly_cap_usd"], cfg["total_cap_usd"]), (1.80, 4.50))
        self.assertEqual(cfg["pricing"]["verified_on"], "2027-01-01")
        self.assertIn("developers.openai.com", cfg["pricing"]["source"])

    def test_cost_formula_includes_cached_reasoning_long_context_and_fast_tier(self):
        self.assertAlmostEqual(orv.cost_usd(CFG, 200_000, 0, 100_000), 1.4)
        self.assertAlmostEqual(orv.cost_usd(CFG, 10_000, 4_000, 2_000), (6000 * 2 + 4000 * 0.1 + 2000 * 10) / 1e6)
        self.assertAlmostEqual(orv.cost_usd(CFG, 300_000, 0, 1000), (300_000 * 2 * 2 + 1000 * 10 * 1.5) / 1e6)
        actual, used = orv.usage_cost(CFG, response([], tier="priority"))
        self.assertAlmostEqual(actual, orv.cost_usd(CFG, 5000, 0, 800) * 6)

    def test_reservation_blocks_at_monthly_and_total_caps_and_counts_open_reservations(self):
        led = orv.empty_ledger()
        worst, _ = orv.worst_case_usd(CFG, 20000)
        self.assertLess(worst, 0.07)
        led["months"]["2027-01"] = 1.80 - worst + 0.001
        with self.assertRaises(orv.Unavailable):
            orv.reserve(led, CFG, "2027-01-05", "a", 20000)
        led["months"]["2027-01"] = 1.0
        led["total_spent_usd"] = 4.50 - worst + 0.001
        with self.assertRaises(orv.Unavailable) as cm:
            orv.reserve(led, CFG, "2027-01-05", "a", 20000)
        self.assertIn("التراكمي", str(cm.exception))
        led = orv.empty_ledger()
        led["months"]["2027-01"] = 1.80 - worst * 1.5
        orv.reserve(led, CFG, "2027-01-05", "a", 20000)            # الحجز الأول يُحتسب فيمنع الثاني
        with self.assertRaises(orv.Unavailable):
            orv.reserve(led, CFG, "2027-01-05", "b", 20000)
        led = orv.empty_ledger()
        led["months"]["2027-01"] = 1.79                              # سقف شهري جديد لا يرث شهرًا سابقًا
        orv.reserve(led, CFG, "2027-02-01", "a", 20000)

    def test_daily_limit_duplicate_digest_and_lock(self):
        led = orv.empty_ledger()
        orv.reserve(led, CFG, "2027-01-05", "a", 1000)
        with self.assertRaises(orv.Unavailable):
            orv.reserve(led, CFG, "2027-01-05", "a", 1000)          # نفس المدخلات
        orv.reserve(led, CFG, "2027-01-05", "b", 1000)
        with self.assertRaises(orv.Unavailable):
            orv.reserve(led, CFG, "2027-01-05", "c", 1000)          # سقف الطلبات اليومي 2
        led["locked"] = "x"
        with self.assertRaises(orv.Unavailable):
            orv.reserve(led, CFG, "2027-01-06", "d", 1000)

    def test_settle_uses_actual_usage_and_locks_on_cost_anomaly(self):
        led = orv.empty_ledger()
        rid, worst = orv.reserve(led, CFG, "2027-01-05", "a", 20000)
        orv.settle(led, rid, 0.031, {"status": "ok"})
        self.assertEqual(led["reservations"], {})
        self.assertAlmostEqual(led["total_spent_usd"], 0.031)
        self.assertAlmostEqual(led["months"]["2027-01"], 0.031)
        rid, worst = orv.reserve(led, CFG, "2027-01-06", "b", 20000)
        orv.settle(led, rid, worst * 2, {"status": "ok"})
        self.assertTrue(led["locked"])                                # تجاوز الحجز ⇒ تجميد حتى مراجعة يدوية


class ReviewFlowTests(Base):
    def fix(self):
        return [{"path": "stories.0.summary_ar", "new": self.data["stories"][0]["summary_ar"] + " ", "reason": "x"},
                {"path": "words.0.ar", "new": "معنى سياقي أدق", "reason": "context"}]

    def test_disabled_and_missing_key_never_call_openai(self):
        h = FakeHTTP(response([]))
        out, rep = self.go(h, cfg={**CFG, "enabled": False})
        self.assertEqual((h.calls, rep["status"], out), (0, "skipped", self.data))
        out, rep = self.go(h, key="")
        self.assertEqual(h.calls, 0)

    def test_success_applies_corrections_records_real_usage_and_checkpoints(self):
        h = FakeHTTP(response(self.fix(), inp=4800, out=900))
        out, rep = self.go(h)
        self.assertEqual(h.calls, 1)
        url, headers, body = h.seen[0]
        self.assertEqual(url, "https://api.openai.com/v1/responses")
        self.assertEqual((body["model"], body["store"], body["reasoning"]["effort"]), ("gpt-6.2-sol", False, "low"))
        self.assertEqual(body["max_output_tokens"], 4000)
        self.assertNotIn("service_tier", body)                        # مستوى Standard فقط (لا Ultrafast/Priority)
        self.assertEqual(headers["Authorization"], "Bearer " + KEY)
        self.assertEqual(out["words"][0]["ar"], "معنى سياقي أدق")
        self.assertEqual(rep["status"], "done")
        self.assertEqual(rep["corrections"], 1)          # الأول لا يغيّر شيئًا فلا يُحتسب
        led = orv.load_ledger()
        self.assertAlmostEqual(led["total_spent_usd"], (4800 * 2 + 900 * 10) / 1e6)
        self.assertEqual(led["reservations"], {})
        self.assertEqual(self.draft["openai"]["status"], "done")
        self.assertTrue(self.cps)                                      # حجز ثم نتيجة: نقطتا حفظ على الأقل
        self.assertGreaterEqual(len(self.cps), 2)

    def test_retry_reuses_checkpoint_and_never_pays_twice(self):
        h = FakeHTTP(response(self.fix()))
        self.go(h)
        h2 = FakeHTTP(response([]))
        out, rep = self.go(h2, data=copy.deepcopy(self.data))
        self.assertEqual(h2.calls, 0)
        self.assertTrue(rep.get("reused_checkpoint"))
        self.assertEqual(out["words"][0]["ar"], "معنى سياقي أدق")
        self.assertEqual(len(orv.load_ledger()["calls"]), 1)

    def test_crash_after_send_without_result_is_not_resent(self):
        led = orv.load_ledger()
        self.go(FakeHTTP(response(self.fix())))
        payload_digest = self.draft["openai"]["digest"]
        self.draft["openai"] = {"digest": payload_digest, "status": "sent", "reservation": "x"}    # محاكاة موت العملية بعد الإرسال
        h = FakeHTTP(response([]))
        out, rep = self.go(h)
        self.assertEqual((h.calls, rep["status"]), (0, "fallback"))

    def test_http_errors_fall_back_release_reservation_and_charge_nothing(self):
        for code, msg in ((401, "Incorrect API key"), (403, "Responses write missing"), (429, "You exceeded your current quota"), (500, "server")):
            self.setUp()
            h = FakeHTTP(http_error(code, msg + " " + KEY))
            out, rep = self.go(h)
            self.assertEqual((rep["status"], out), ("fallback", self.data), code)
            led = orv.load_ledger()
            self.assertEqual((led["total_spent_usd"], led["reservations"]), (0.0, {}), code)
            self.assertNotIn(KEY, json.dumps(rep) + json.dumps(led) + json.dumps(self.draft), code)

    def test_timeout_after_send_charges_worst_case_and_falls_back(self):
        out, rep = self.go(FakeHTTP(TimeoutError("read timed out")))
        self.assertEqual(rep["status"], "fallback")
        led = orv.load_ledger()
        self.assertGreater(led["total_spent_usd"], 0.02)               # متحفَّظ: أسوأ حالة
        self.assertEqual(led["reservations"], {})

    def test_invalid_or_incomplete_response_falls_back_but_real_cost_is_recorded(self):
        for r in (response([], status="incomplete"), response([], text="not json"), response([], text='{"x":1}')):
            self.setUp()
            h = FakeHTTP(r)
            out, rep = self.go(h)
            self.assertEqual((rep["status"], out), ("fallback", self.data))
            self.assertGreater(orv.load_ledger()["total_spent_usd"], 0)

    def test_budget_exhausted_falls_back_without_any_request(self):
        led = orv.empty_ledger()
        led["total_spent_usd"] = 4.49
        orv.save_ledger(led)
        h = FakeHTTP(response([]))
        out, rep = self.go(h)
        self.assertEqual((h.calls, rep["status"]), (0, "fallback"))
        self.assertIn("التراكمي", rep["reason"])

    def test_unsaved_reservation_in_ci_sends_nothing(self):
        h = FakeHTTP(response([]))
        with mock.patch.dict("os.environ", {"CHECKPOINT_COMMIT": "1"}):
            out, rep = self.go(h, checkpoint=lambda m: False)
        self.assertEqual((h.calls, rep["status"]), (0, "fallback"))
        self.assertEqual(orv.load_ledger()["reservations"], {})

    def test_expiry_date_stops_paid_review(self):
        h = FakeHTTP(response([]))
        with mock.patch.object(nlz, "check_not_expired", side_effect=nlz.Stop("انتهت فترة التشغيل")):
            out, rep = self.go(h)
        self.assertEqual((h.calls, rep["status"]), (0, "skipped"))
        cfg = json.loads((ROOT / "config/news_activation.json").read_text(encoding="utf-8"))
        self.assertEqual((cfg["activated"], cfg["months"]), ("2026-12-08", 6))      # 8 يونيو 2027 كما هو، بلا تمديد تلقائي

    def test_only_whitelisted_paths_apply_and_validation_breaking_edits_are_rejected(self):
        bad = [{"path": "words.0.en", "new": "hacked"}, {"path": "stories.0.news_ids", "new": "x"}, {"path": "stories.5.summary", "new": "x"},
               {"path": "stories.0.summary_ar", "new": "this is English only text"},        # عربية مطلوبة
               {"path": "stories.0.summary", "new": "Word " * 400},                       # يتجاوز ميزانية الصوت/الطول
               {"path": "words.1.ar", "new": "معنى جيد"}]
        out, rep = self.go(FakeHTTP(response(bad)))
        self.assertEqual(rep["status"], "done")
        self.assertEqual(rep["corrections"], 1)
        self.assertEqual(out["words"][1]["ar"], "معنى جيد")
        self.assertEqual(out["words"][0]["en"], self.data["words"][0]["en"])
        self.assertEqual(out["stories"][0]["news_ids"], self.data["stories"][0]["news_ids"])
        self.assertGreaterEqual(rep["rejected"], 5)
        self.assertEqual(nd.validate(out, self.cands, 5000, False), [])

    def test_two_stories_and_twenty_words_structure_cannot_change(self):
        out, rep = self.go(FakeHTTP(response([{"path": "words.19.ar", "new": "س"}])))
        self.assertEqual(len(out["words"]), len(self.data["words"]))
        self.assertEqual(len(out["stories"]), len(self.data["stories"]))


class PipelineIntegrationTests(unittest.TestCase):
    """التشغيل الكامل: Gemini معطّل ⇒ Groq يولّد؛ OpenAI يراجع أخيرًا؛ وبعد فشله يُنشر الدرس بالمراجعة المجانية."""

    def setUp(self):
        self.pt = tlp.PartsTests("run_daily")
        self.pt.setUp()
        self.addCleanup(self.pt.doCleanups)
        self.full = self.pt.full

    def run_day(self, http, enabled=True):
        def dead(t, k, **kw):
            raise nlz.Stop("HTTP 503")
        def groq(t, k, **kw):
            if not tnd.PART.search(t):
                return {"stories": [], "words_ar": {}}
            return tnd.component(self.full, t)
        cfg = {**CFG, "enabled": enabled}
        with mock.patch.object(orv, "config", lambda: cfg), mock.patch.object(orv, "http_post", http), \
                mock.patch.dict("os.environ", {"OPENAI_API_KEY": KEY}):
            return self.pt.run_daily(dead, groq=groq, key="gsk_x")

    def test_openai_final_review_applies_and_is_recorded(self):
        calls = []
        def http(cfg, body, key, opener=None):
            calls.append(body)
            return response([{"path": "words.0.ar", "new": "معنى بعد مراجعة OpenAI"}])
        path = self.run_day(http)
        lesson = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(len(calls), 1)
        self.assertEqual(lesson["review"]["openai"]["status"], "done")
        self.assertEqual(lesson["review"]["openai"]["corrections"], 1)
        self.assertEqual(lesson["levels"]["intermediate"]["words"][0][1], "معنى بعد مراجعة OpenAI")
        self.assertNotIn(KEY, path.read_text(encoding="utf-8"))
        self.assertNotIn("instructions", json.dumps(lesson))

    def test_openai_failure_does_not_interrupt_the_lesson(self):
        def http(cfg, body, key, opener=None):
            raise orv.Definitive("HTTP 429 quota")
        path = self.run_day(http)
        lesson = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(lesson["review"]["openai"]["status"], "fallback")
        self.assertIn(lesson["review"]["model"], ("groq:openai/gpt-oss-120b", "groq"))    # المراجعة المجانية بقيت
        self.assertEqual(len(lesson["levels"]["intermediate"]["stories"]), 6)

    def test_disabled_feature_makes_no_request(self):
        def http(*a, **k):
            raise AssertionError("no request allowed")
        path = self.run_day(http, enabled=False)
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["review"]["openai"]["status"], "skipped")


class ProductionConfigTests(unittest.TestCase):
    def test_enabled_after_live_check_with_standard_tier_only(self):
        cfg = orv.config()
        self.assertTrue(cfg["enabled"])
        self.assertNotIn("service_tier", json.dumps(orv.build_request(cfg, {"stories": []})[0]))
        led = json.loads((ROOT / "audio/openai-ledger.json").read_text(encoding="utf-8"))
        self.assertLessEqual(led["total_spent_usd"], 4.50)
        self.assertEqual(led["reservations"], {})


class SecurityTests(unittest.TestCase):
    def test_key_only_from_secrets_env_and_never_in_repo_browser_or_logs(self):
        wf = (ROOT / ".github/workflows/news-daily.yml").read_text(encoding="utf-8")
        self.assertIn("OPENAI_API_KEY: ${{ secrets.OPENAI_API_KEY }}", wf)
        self.assertIn("sk-", orv.KEY_PATTERN.pattern)
        self.assertNotIn(KEY, orv.sanitize("error " + KEY, KEY))
        self.assertNotIn("Bearer abcdefghijkl", orv.sanitize("Authorization: Bearer abcdefghijkl", ""))
        for p in (ROOT / "site").glob("*.js"):
            self.assertNotIn("OPENAI_API_KEY", p.read_text(encoding="utf-8"), p.name)
        src = (ROOT / "scripts/openai_review.py").read_text(encoding="utf-8")
        self.assertNotIn("print(key", src)
        self.assertNotIn("chat/completions", src)                       # Responses API فقط

    def test_no_purchase_or_upgrade_capability_exists(self):
        src = (ROOT / "scripts/openai_review.py").read_text(encoding="utf-8") + (ROOT / "scripts/openai_check.py").read_text(encoding="utf-8")
        for word in ("billing", "topup", "top_up", "auto_recharge", "subscription", "checkout"):
            self.assertNotIn(word, src.lower())


if __name__ == "__main__":
    unittest.main()
