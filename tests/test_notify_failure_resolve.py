import sys, unittest
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import notify_failure as nf


class ResolveTests(unittest.TestCase):
    def test_closes_open_issue(self):
        calls = []
        def gh(args):
            calls.append(args)
            return SimpleNamespace(stdout="17\n", stderr="", returncode=0)
        self.assertEqual(nf.resolve("2026-12-10", "u", gh=gh), "closed #17")
        self.assertEqual(calls[1][:3], ["issue", "close", "17"])

    def test_nothing_to_close(self):
        self.assertEqual(nf.resolve("2026-12-10", "u", gh=lambda a: SimpleNamespace(stdout="", stderr="", returncode=0)), "no open issue")


if __name__ == "__main__":
    unittest.main()
