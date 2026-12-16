import re, sys, unittest
from pathlib import Path
import yaml
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import news_daily as nd


class ScheduleTests(unittest.TestCase):
    def setUp(self):
        self.wf = yaml.safe_load((ROOT / ".github/workflows/news-daily.yml").read_text(encoding="utf-8"))

    def test_nine_am_ottawa_slots_for_both_offsets(self):
        crons = {c["cron"] for c in self.wf[True]["schedule"]}
        # 9:00/9:10/9:20 EDT=13 UTC، EST=14 UTC (كما هي)، وتُضاف مواعيد احتياطية متأخرة لأن جدولة GitHub قد تتأخر ساعات
        self.assertTrue({f"{m} {h} * * *" for h in (13, 14) for m in (0, 10, 20)} <= crons)
        self.assertNotIn("0 7 * * *", crons)

    def test_gate_decides_by_actual_ottawa_clock_not_cron_hour(self):
        # البوابة القديمة كانت تُسقط تشغيلات 13:xx المتأخرة وتُبقي المتأخرة جدًا؛ الجديدة تقرأ ساعة أوتاوا الفعلية (scripts/reliability.py)
        text = (ROOT / ".github/workflows/news-daily.yml").read_text(encoding="utf-8")
        self.assertIn("scripts/reliability.py", text)
        self.assertNotIn('"$CRON" ==', text)


class NoFalseClaimsTests(unittest.TestCase):
    def test_prompt_forbids_programme_claims_and_uses_signals(self):
        p = nd.prompt([{"id": 1, "video": True, "title": "t", "desc": "d"}], "x", 4000, False, 5)
        self.assertIn("never claim a story was shown on any TV programme", p)
        self.assertIn("[video]", p)

    def test_site_and_lessons_never_claim_the_programme(self):
        for f in list((ROOT / "site").glob("*.js")) + list((ROOT / "site").glob("*.html")) + list((ROOT / "site/lessons").glob("*.json")):
            self.assertNotRegex(f.read_text(encoding="utf-8"), r"(?i)world now", f.name)


if __name__ == "__main__":
    unittest.main()
