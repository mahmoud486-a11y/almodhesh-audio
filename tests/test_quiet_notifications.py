"""سياسة الإشعارات الهادئة: لا بريد لمحاولة فاشلة ولا لإثراء اختياري؛ بريد يومي واحد 11 مساءً؛ بريد فوري لخطر مالي/أمني فقط؛ والحقيقة تبقى ظاهرة."""
import os
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import news_lesson as nl  # noqa: E402
import notify_failure as nf  # noqa: E402
import quiet  # noqa: E402
import reliability as rel  # noqa: E402
import security_scan  # noqa: E402

TZ = ZoneInfo("America/Toronto")
W = lambda n: (ROOT / ".github/workflows" / n).read_text(encoding="utf-8")  # noqa: E731
Y = lambda n: yaml.safe_load(W(n))  # noqa: E731


class FakeGh:
    def __init__(self, existing=None):
        self.calls, self.existing = [], existing or {}

    def __call__(self, args):
        self.calls.append(args)
        out = ""
        if args[:2] == ["issue", "list"]:
            title = args[args.index("--search") + 1].replace("in:title ", "")
            out = "7" if title in self.existing else ""
        return subprocess.CompletedProcess(args, 0, stdout=out, stderr="")

    def created(self):
        return [c for c in self.calls if c[:2] == ["issue", "create"]]


class DailyWorkflowIsQuiet(unittest.TestCase):
    def test_generation_failure_does_not_fail_the_run(self):
        steps = {s.get("name"): s for s in Y("news-daily.yml")["jobs"]["lesson"]["steps"]}
        gen = steps["Generate lesson and audio (checkpointed, resumable)"]
        self.assertTrue(gen["continue-on-error"])
        for n in ("Build site data", "Commit"):
            self.assertTrue(steps[n]["continue-on-error"], n)

    def test_failure_stays_visible_not_hidden(self):
        s = W("news-daily.yml")
        self.assertIn("::warning title=محاولة لم تكتمل", s)
        self.assertIn("steps.gen.outcome", s)
        self.assertIn("audio/daily-state.json", s)

    def test_no_per_failure_issue_and_success_only_closes_on_real_success(self):
        s = W("news-daily.yml")
        self.assertNotIn("--if-persistent", s)
        self.assertNotIn("(failure() || cancelled())", s)
        steps = {x.get("name"): x for x in Y("news-daily.yml")["jobs"]["lesson"]["steps"]}
        self.assertIn("steps.gen.outcome == 'success'", steps["Close failure issue after success"]["if"])

    def test_daily_alert_step_and_late_crons(self):
        crons = [c["cron"] for c in Y("news-daily.yml")[True]["schedule"]]
        self.assertIn("17 3 * * *", crons)
        self.assertIn("17 4 * * *", crons)
        s = W("news-daily.yml")
        self.assertIn("--daily-alert", s)
        self.assertIn("always()", s.split("Daily alert")[1].split("run:")[0])

    def test_recovery_schedule_and_attempt_limits_untouched(self):
        self.assertEqual((rel.MAX_ATTEMPTS, rel.COOLDOWN_MIN, rel.START_HOUR), (8, 20, 9))
        crons = [c["cron"] for c in Y("news-daily.yml")[True]["schedule"]]
        self.assertGreaterEqual(len(crons), 18)
        self.assertIn("0 14 * * *", crons)


class OptionalWorkflowsAreQuiet(unittest.TestCase):
    def test_optional_jobs_never_fail_the_run_and_wait_for_the_lesson(self):
        for f, job in (("word-audio.yml", "words"), ("word-context.yml", "context"), ("word-examples.yml", "examples")):
            self.assertTrue(Y(f)["jobs"][job]["continue-on-error"], f)
        for f in ("word-audio.yml", "word-context.yml"):
            steps = Y(f)["jobs"]["words" if "audio" in f else "context"]["steps"]
            gate = next(s for s in steps if s.get("id") == "ready")
            self.assertIn("quiet.py", gate["run"])
            later = [s for s in steps if s.get("name") and not s["name"].startswith("Gate") and "checkout" not in str(s.get("uses", ""))]
            self.assertTrue(all("steps.ready.outputs.ready" in str(s.get("if", "")) for s in later), f)

    def test_financial_tests_still_block_word_audio_generation(self):
        steps = Y("word-audio.yml")["jobs"]["words"]["steps"]
        names = [s.get("name") for s in steps]
        self.assertLess(names.index("Offline tests"), names.index("Generate word recordings (guarded)"))
        self.assertNotIn("continue-on-error", steps[names.index("Offline tests")])   # الاختبار الفاشل يمنع التوليد المدفوع

    def test_deploy_failures_are_silent_but_retried(self):
        d = Y("deploy-pages.yml")["jobs"]
        self.assertTrue(d["build"]["continue-on-error"] and d["deploy"]["continue-on-error"])

    def test_gate_only_after_lesson_published(self):
        with tempfile.TemporaryDirectory() as t:
            now = datetime(2026, 12, 19, 12, 0, tzinfo=TZ)
            with mock.patch.object(rel.dl, "LESSONS_DIR", Path(t)):
                self.assertFalse(quiet.ready("workflow_run", now))
                (Path(t) / "2026-12-19.json").write_text('{"key":"2026-12-19","pending_audio":true}')
                self.assertFalse(quiet.ready("workflow_run", now))
                (Path(t) / "2026-12-19.json").write_text('{"key":"2026-12-19"}')
                self.assertTrue(quiet.ready("workflow_run", now))
            self.assertTrue(quiet.ready("workflow_dispatch", now))


class DailyAlert(unittest.TestCase):
    def at(self, h, m=17, day=19):
        return datetime(2026, 12, day, h, m, tzinfo=TZ)

    def test_silent_all_day(self):
        gh = FakeGh()
        for h in range(1, 23):
            self.assertEqual(nf.daily_alert(self.at(h), {}, gh, published=False, deployed=None, owner="o"), "not alert time")
        self.assertEqual(gh.calls, [])

    def test_one_alert_at_11pm_if_unpublished(self):
        gh = FakeGh()
        self.assertEqual(nf.daily_alert(self.at(23), {"2026-12-19": {"attempts": 8, "outcome": "stopped"}}, gh, published=False, deployed=None, owner="o"), "created")
        self.assertEqual(len(gh.created()), 1)
        body = gh.created()[0][gh.created()[0].index("--body") + 1]
        self.assertIn("8", body)

    def test_no_second_alert_same_day_and_no_comment_spam(self):
        title, _ = nf.build("2026-12-19", "o", "", False, "")
        gh = FakeGh({title: 1})
        self.assertEqual(nf.daily_alert(self.at(23), {}, gh, published=False, deployed=None, owner="o"), "already alerted today")
        self.assertEqual(gh.created(), [])
        self.assertFalse([c for c in gh.calls if c[:2] == ["issue", "comment"]])

    def test_no_alert_if_published(self):
        gh = FakeGh()
        self.assertEqual(nf.daily_alert(self.at(23), {}, gh, published=True, deployed="2026-12-19", owner="o"), "published: no alert")
        self.assertEqual(gh.created(), [])

    def test_after_midnight_checks_previous_day(self):
        gh = FakeGh()
        self.assertEqual(nf.daily_alert(self.at(0, 9, day=20), {}, gh, published=False, deployed=None, owner="o"), "created")
        self.assertIn("2026-12-19", " ".join(gh.created()[0]))


class ImmediateAlertsOnlyForRealRisk(unittest.TestCase):
    def test_overage_flags_are_critical_but_low_balance_is_not(self):
        base = {"character_limit": 100000, "character_count": 10000, "max_credit_limit_extension": 0, "can_extend_character_limit": False}
        with self.assertRaises(nl.Critical):
            nl.check_subscription({**base, "max_credit_limit_extension": 5000}, 100)
        with self.assertRaises(nl.Critical):
            nl.check_subscription({**base, "can_extend_character_limit": True}, 100)
        with self.assertRaises(nl.Stop) as cm:
            nl.check_subscription({**base, "character_count": 99990}, 5000)
        self.assertNotIsInstance(cm.exception, nl.Critical)   # رصيد منخفض ≠ خطر: يظهر في البلاغ اليومي إن عطّل الدرس

    def test_critical_alert_once_and_never_without_token(self):
        gh = FakeGh()
        with mock.patch.dict(os.environ, {"GH_TOKEN": "x", "OWNER": "o"}):
            self.assertEqual(nf.alert_critical("financial", "reason", gh), "created")
            title = gh.created()[0][gh.created()[0].index("--title") + 1]
            self.assertIn("مالي", title)
            self.assertEqual(nf.alert_critical("financial", "reason", FakeGh({title: 1})), "already open")
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(nf.alert_critical("financial", "reason", gh), "no token: skipped")

    def test_security_scan_flags_a_key_and_repo_is_clean(self):
        self.assertEqual(security_scan.scan(), [])
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "a.js").write_text("const k='AIza" + "A" * 35 + "'")
            (Path(t) / "b.js").write_text("const ok=1")
            self.assertEqual(security_scan.scan(Path(t), ["a.js", "b.js"]), ["a.js"])

    def test_financial_safeguards_untouched(self):
        self.assertEqual((nl.DAILY_CAP,), (4500,))
        s = (ROOT / "scripts/news_lesson.py").read_text(encoding="utf-8")
        for needle in ("max_credit_limit_extension", "can_extend_character_limit", "رصيد ElevenLabs غير كافٍ"):
            self.assertIn(needle, s)


if __name__ == "__main__":
    unittest.main()
