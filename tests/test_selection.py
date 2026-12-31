"""اختيار أهم خبرين عالميين: هرمية الأهمية، الفيديو والتكرار مؤشران داعمان فقط، عناصر breaking تُبقى، ومنع حدثين متطابقين.
المعايير والتحقق نفسهما لـGemini وGroq."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import news_daily as nd  # noqa: E402
import lesson_parts as lp  # noqa: E402
import news_lesson as nl  # noqa: E402


def item(title, desc, cat="News", video=False):
    return {"title": title, "desc": desc, "url": "https://www.aljazeera.com/news/" + title[:8].replace(" ", "-"), "pub": "", "category": cat, "video": video}


ITEMS = [
    item("Earthquake of magnitude 7.8 strikes southern Turkey, hundreds feared dead", "Rescue teams search collapsed buildings in Kahramanmaras after the powerful earthquake struck before dawn."),
    item("Turkey earthquake: rescue teams search collapsed buildings", "Hundreds feared dead after the earthquake in Kahramanmaras as rescuers search collapsed buildings.", video=True),
    item("Turkey earthquake death toll rises as rescuers search rubble", "Kahramanmaras earthquake rescuers search collapsed buildings, death toll rises.", video=True),
    item("Russia strikes energy grid in Kharkiv region", "Missiles hit power stations in Kharkiv overnight, officials say.", video=True),
    item("Russian court jails opposition activist for eight years", "A Moscow court sentenced the activist on charges of discrediting the army.", video=True),
    item("Iran and the IAEA agree on new inspection framework", "Nuclear inspectors will return to Iranian sites under a framework announced in Vienna.", cat="News"),
    item("Local team wins cup final", "Fans celebrate.", cat="Sport"),
    item("Why the chip war matters", "An analysis.", cat="Opinions"),
    item("Central bank announces emergency rate decision after currency collapse in Argentina", "This is a breaking news story, which we will update shortly. Argentina's central bank raised rates sharply as the peso fell by a third against the dollar."),
    item("Explosion reported", "This is a breaking news story, more to follow."),
]


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.c = nd.candidates(ITEMS)

    def test_breaking_items_with_enough_facts_are_kept_and_boilerplate_removed(self):
        titles = [c["title"] for c in self.c]
        arg = next(c for c in self.c if "Argentina" in c["title"])
        self.assertTrue(arg["breaking"])
        self.assertNotIn("breaking news story", arg["desc"].lower())
        self.assertIn("peso fell", arg["desc"])
        self.assertNotIn("Explosion reported", titles)          # لا حقائق كافية للملخص: يُحذف
        self.assertNotIn("Local team wins cup final", titles)   # رياضة/رأي ما زالا مستبعدين
        self.assertNotIn("Why the chip war matters", titles)

    def test_related_reports_are_grouped_and_same_country_developments_are_not(self):
        by = {k: next(c for c in self.c if c["title"].startswith(k)) for k in ("Russia strikes", "Russian court")}
        quake = [c for c in self.c if "earthquake" in c["title"].lower()]
        self.assertEqual(len(quake), 3)
        self.assertTrue(all(c["related"] == 2 for c in quake))
        for t in ("Russia strikes", "Russian court"):
            self.assertEqual(by[t]["related"], 0)               # روسيا في الخبرين لكنهما تطوران منفصلان
        self.assertFalse(nd.same_event(by["Russia strikes"], by["Russian court"]))
        self.assertFalse(nd.same_event(by["Russia strikes"], by["Russian court"], strict=True))

    def test_prompt_hierarchy_makes_video_and_repetition_secondary_for_both_prompts(self):
        sel = lp.select_prompt(self.c, "x", 2)
        full = nd.prompt(self.c, "x", 4000, False, 2)
        for text in (sel, full):
            self.assertIn("absolute priority", text)
            self.assertIn("supporting indicator only", text)
            self.assertIn("secondary indicator only", text)
            self.assertIn("must NOT be skipped because it has no video or only one entry", text)
            self.assertIn("genuinely DIFFERENT events", text)
            self.assertIn("never claim a story was shown on any TV programme", text)
            self.assertIn("no category or region quotas", text)
            self.assertNotIn("prefer stories that have a [video]", text)
            self.assertIn("[article, breaking]", text.replace("[article, breaking, ", "[article, breaking]"))
            self.assertIn("2 related report(s)", text)
        self.assertLess(sel.index("1. Global importance"), sel.index("5. A [video] item"))

    def test_same_event_selection_is_rejected_but_two_distinct_events_pass(self):
        ids = {k: next(c["id"] for c in self.c if c["title"].startswith(k)) for k in ("Russia strikes", "Russian court", "Iran and the")}
        quake = [c["id"] for c in self.c if "earthquake" in c["title"].lower()]
        same = {"stories": [{"news_ids": [quake[0]]}, {"news_ids": [quake[1]]}]}
        self.assertTrue(any("same event" in e for e in lp.check_select(same, self.c, 2)))
        two_in_ru = {"stories": [{"news_ids": [ids["Russia strikes"]]}, {"news_ids": [ids["Russian court"]]}]}
        self.assertEqual(lp.check_select(two_in_ru, self.c, 2), [])      # بلد واحد وحدثان مختلفان: مقبول
        ok = {"stories": [{"news_ids": [quake[0], quake[1]]}, {"news_ids": [ids["Iran and the"]]}]}
        self.assertEqual(lp.check_select(ok, self.c, 2), [])

    def test_gemini_and_groq_receive_identical_selection_prompt_and_validation(self):
        seen = {"gemini": [], "groq": []}
        quake = [c["id"] for c in self.c if "earthquake" in c["title"].lower()]
        iran = next(c["id"] for c in self.c if c["title"].startswith("Iran"))
        def good(t):
            return {"stories": [{"news_ids": [quake[0]]}, {"news_ids": [iran]}]}
        bad = {"stories": [{"news_ids": [quake[0]]}, {"news_ids": [quake[2]]}]}
        def gem(t, k, **kw):
            seen["gemini"].append(t)
            return bad                       # Gemini يعطي حدثًا مكررًا: يُرفض بالقاعدة نفسها
        def groq(t, k, **kw):
            seen["groq"].append(t)
            return good(t)
        chain = lp.Chain(gem, "k", groq=groq, groq_key="gsk", deadline=1e18, clock=lambda: 0, pass_deadline=False)
        out = chain.ask(lp.select_prompt(self.c, "x", 2), lambda d: lp.check_select(d, self.c, 2))
        self.assertEqual(out, good(None))
        self.assertTrue(seen["groq"][0].startswith(seen["gemini"][0]))      # الموجّه نفسه حرفيًا (يضاف لـGroq سبب الرفض فقط)
        self.assertIn("same event", seen["groq"][0][len(seen["gemini"][0]):])


if __name__ == "__main__":
    unittest.main()
