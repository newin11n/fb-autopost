import unittest
from datetime import datetime,timedelta
from unittest.mock import patch
import autopost as a
import free_feeds as f

NOW=datetime(2026,12,25,9,20,tzinfo=f.BKK)
def st(v,area="กรุงเทพ",t="09:00",d="2026-12-25",kind="GROUND"):
    return {"areaTH":area,"stationType":kind,"AQILast":{"date":d,"time":t,"PM25":{"value":str(v)}}}

class Feeds(unittest.TestCase):
    def setUp(self): f._memo.clear()
    tearDown=setUp
    def test_bad_old_and_mobile_stations_ignored(self):
        rows=f.parse_air({"stations":[st(50),st(-1),st("N/A"),st(99,t="04:00"),st(99,d="2026-12-21"),st(99,kind="MOBILE"),{"AQILast":None}]},NOW)
        self.assertEqual([r["pm25"] for r in rows],[50.0])
    def test_facts_need_enough_stations_and_exclude_exact_standard(self):
        self.assertEqual(f.dust_facts(f.parse_air({"stations":[st(50)]*5},NOW)),"")
        t=f.dust_facts(f.parse_air({"stations":[st(80)]+[st(37.5)]*40},NOW))
        self.assertIn("จำนวน 1 จาก 41",t);self.assertIn("สีแดง (เกิน 75) 1",t)
    def test_note_only_for_dust(self):
        f._memo["Air4Thai"]=f.parse_air({"stations":[st(50)]*40},NOW)
        self.assertTrue(f.dust_note({"title":"กทม. ฝุ่น PM2.5 พุ่ง"}))
        self.assertFalse(f.dust_note({"title":"การเมืองฝุ่นตลบ แย่งเก้าอี้"}));self.assertFalse(f.dust_note({"title":"น้ำท่วม"}))
        self.assertFalse(f.dust_note({"title":"ปืนใหญ่ เตรียมปัดฝุ่นแผนล่า วินิ เสริมหอก"}));self.assertTrue(f.dust_note({"title":"เช้านี้ค่าฝุ่นกรุงเทพสีแดง"}))
    def test_story_only_on_heavy_days_and_not_cut(self):
        f._memo["Air4Thai"]=f.parse_air({"stations":[st(50)]*9+[st(20)]*40},NOW); self.assertIsNone(f.dust_story())
        f._memo["Air4Thai"]=f.parse_air({"stations":[st(50,"ก"*200)]*12+[st(45,"ข"*200,kind="BKK")]+[st(20)]*40},NOW)
        s=f.dust_story(); self.assertEqual(len(s["_extra"]),4); self.assertTrue(all(e["title"].endswith(")") for e in s["_extra"]))
    def test_site_down_is_harmless(self):
        with patch.object(f.requests,"get",side_effect=f.requests.ConnectionError()) as g:
            self.assertEqual(f.dust_note({"title":"ฝุ่น"}),"");self.assertIsNone(f.dust_story());self.assertEqual(f.trends(),[])
            self.assertEqual(g.call_count,2)
    def test_trends(self):
        x='<item><title>เวลา</title><ht:news_item_title>รัสเซีย ยูเครน หยุดยิงคริสต์มาสชั่วคราว 48 ชั่วโมง</ht:news_item_title></item><item><title>wetter</title><ht:news_item_title>Wetter</ht:news_item_title></item>'
        t=f.parse_trends(x);self.assertEqual(len(t),1)
        items=[{"title":"เปิดเวลาทำการธนาคารปีใหม่","_score":8},{"title":"ยูเครน-รัสเซีย หยุดยิงคริสต์มาสชั่วคราว 48 ชั่วโมงแล้ว","_score":8},{"title":"ข่าวใหญ่กว่า","_score":10}]
        self.assertEqual([i["title"][:4] for i in f.trending_first(items,t,a.dup_of)],["ข่าว","ยูเค","เปิด"])
if __name__=="__main__":unittest.main()
