import json
import unittest
from unittest.mock import patch
import autopost as a

LATEST_HEADLINE = "ผมต้องการย้ายออกจาก เรอัล มาดริด ในเดือนมกราคมนี้"
LATEST_CAPTION = """⚪️ ผมต้องการย้ายออกจาก เรอัล มาดริด ในเดือนมกราคมนี้

เอ็นดริก วัย 20 ปี ประกาศอย่างเป็นทางการและต่อหน้าสาธารณชนว่าต้องการอำลา เรอัล มาดริด ในเดือนมกราคมนี้ โดยเป็นคำพูดที่กล่าวขึ้นที่ อาบีล่า หลังจบเกมโกปา ซึ่งทำให้ เรอัล มาดริด และ มูรินโญ่ ยืนยันหนักแน่นว่าประตูทางออกถูกปิดตาย"""
PREVIOUS = """⚪️ ราอูล อาเซนซิโอ ออกโรงพูดถึงมหากาพย์ข่าวของ เอ็นดริก เกี่ยวกับอนาคตในทัพ เรอัล มาดริด

อาเซนซิโอ ออกมาแสดงความเห็นถึงประเด็นที่ เอ็นดริก ต้องการย้ายออกจากทีมเพื่อหาโอกาสลงเล่น

ก่อนหน้านี้ เอ็นดริก ตกเป็นข่าวใหญ่ตลอดช่วงหน้าหนาว โดยเจ้าตัวระบุว่า "มูรินโญ่ เป็นโค้ชที่ยอดเยี่ยม แต่ผมต้องการย้ายออกไป เพื่อหาโอกาสและได้ลงเล่น" ทว่ากุนซือใหญ่ตอบกลับอย่างเด็ดขาดว่า "เอ็นดริก จะไม่ย้าย เขาจะอยู่ต่อ เรื่องนี้ตัดสินใจแล้ว" """
SOURCE = """Endrick, de 20 años, anunció de manera oficial y pública que quiere dejar el Real Madrid el próximo mes de enero. Unas palabras dichas en Ávila, tras el partido de Copa, que provocaron que el Real Madrid y Mourinho insistieran en que las puertas de salida están cerradas. """
PAGE = {"id": "windista", "name": "Windista", "card_style": "windista_x"}
ITEM = {"id": "latest", "title": "Endrick aprieta para dejar el Real Madrid en enero", "_text": SOURCE}
POST = {"headline": LATEST_HEADLINE, "speaker": "เอ็นดริก", "caption": LATEST_CAPTION}

class DuplicateContextTests(unittest.TestCase):
    def setUp(self):
        self.p = patch.object(a, "PAGE_CONTEXT", {})
        self.h = patch.object(a, "PAGE_HEADS", {})
        self.p.start(); self.h.start()
        self.addCleanup(self.p.stop); self.addCleanup(self.h.stop)

    def test_actual_duplicate_blocked_even_if_model_would_publish(self):
        a.remember_post_context("windista", PREVIOUS)
        with patch.object(a, "ai_gemini", return_value='{"decision":"publish"}') as model, patch.object(a.qg, "put"):
            result = a.recovery_gate(ITEM, POST, PAGE, {}, a.PAGE_HEADS["windista"])
        self.assertEqual(result, (False, "duplicate"))
        model.assert_not_called()

    def test_genuine_new_event_not_blocked_by_archived_quote_rule(self):
        a.remember_post_context("windista", PREVIOUS)
        item = dict(ITEM, title="Endrick firma por el Milan", _text="Club official transfer agreement confirmed. " * 8)
        new_post = dict(POST, headline="ทางการ เอ็นดริก ย้ายไป เอซี มิลาน")
        with patch.object(a, "ai_gemini", return_value='{"decision":"publish"}') as model:
            self.assertEqual(a.recovery_gate(item,new_post,PAGE,{},a.PAGE_HEADS["windista"]),(True,"publish"))
        model.assert_called_once()

    def test_new_interview_mentioning_old_venue_only_not_hard_blocked(self):
        a.remember_post_context("windista", PREVIOUS)
        item = dict(ITEM,_text="New interview today in Madrid about his future, with background of the previous match in Ávila. " * 3)
        with patch.object(a, "ai_gemini", return_value='{"decision":"publish"}') as model:
            self.assertEqual(a.recovery_gate(item,POST,PAGE,{},a.PAGE_HEADS["windista"]),(True,"publish"))
        model.assert_called_once()

    def test_actual_bodies_and_speaker_reach_editorial_model(self):
        a.remember_post_context("windista", PREVIOUS)
        a.remember_post_context("tao", "private unrelated other page")
        item = dict(ITEM,_text="Fresh source article text with evidence. " * 10)
        with patch.object(a, "ai_gemini", return_value='{"decision":"publish"}') as model:
            a.recovery_gate(item,POST,PAGE,{},a.PAGE_HEADS["windista"])
        payload = json.loads(model.call_args.args[0].split("SOURCE DATA:\n")[-1])
        self.assertEqual(payload["speaker"], "เอ็นดริก")
        self.assertTrue(any("ผมต้องการย้ายออกไป" in x["body"] for x in payload["similar_prior_post_bodies"]))
        self.assertFalse(any("private unrelated" in x["body"] for x in payload["similar_prior_post_bodies"]))

    def test_prewrite_checks_caption_excerpt_not_just_headline(self):
        a.remember_post_context("windista", PREVIOUS)
        with patch.object(a, "ai_gemini", return_value='{"duplicates":[]}') as model, patch.object(a.qg,"get",return_value=None):
            a.drop_known_stories([dict(ITEM,summary="A repeat quote")],PAGE,{},a.PAGE_HEADS["windista"])
        prompt = model.call_args.args[0]
        self.assertIn("ต้องการย้ายออกจากทีม", prompt)
        self.assertIn("caption_excerpt", prompt)

if __name__ == "__main__":
    unittest.main()
