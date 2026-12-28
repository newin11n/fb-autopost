import unittest
from unittest.mock import patch
import time
import yaml
import tao_editorial as t
import autopost as a

NOW=1760000000
def item(title,source,age=0.5):
    return {"title":title,"source":source,"ts":NOW-age*3600}
class TaoRadar(unittest.TestCase):
    def test_investigative_update_ahead_of_routine_pr(self):
        rows=[item("กระทรวงแจก 8 ของขวัญปีใหม่ 2570","มติชน",.1),item("ศาลฎีกานัดชี้รับฟ้องคดีฮั้ว สว. 77 ราย","ข่าวสด",.6),item("ศาลฎีกาลุ้นรับฟ้องคดีฮั้ว สว. 77 ราย","The Reporters",.8)]
        t.annotate(rows,[],a.dup_of,NOW)
        self.assertEqual(rows[0]["_tao_radar"]["routine"],True)
        self.assertGreater(rows[1]["_tao_radar"]["related_outlets"],0)
        self.assertIs(sorted(rows,key=t.candidate_key)[0],rows[1])
        self.assertLess(t.publish_key(8,rows[1]),t.publish_key(8,rows[0]))
    def test_health_and_rights_over_generic_travel(self):
        rows=[item("วันนี้กรมการขนส่งเผยยอดเดินทาง 1 ล้านคน","A"),item("ผลตรวจน้ำประปาพบสารหนูเกินมาตรฐาน เตือนหยุดใช้","B"),item("ประกันสังคมเปิดหลักฐานงบผู้ประกันตน","C")]
        t.annotate(rows,[],a.dup_of,NOW)
        self.assertEqual(rows[0]["_tao_radar"]["routine"],True)
        self.assertTrue(all(r["_tao_radar"]["desk"] for r in rows[1:]))
        self.assertEqual(sorted(rows,key=t.candidate_key)[-1],rows[0])
    def test_same_room_does_not_inflate_coverage(self):
        rows=[item("ศาลฎีกานัดชี้รับฟ้องคดีฮั้ว สว. 77 ราย","ข่าวสด"),item("ศาลฎีกานัดชี้รับฟ้องคดีฮั้ว สว. 77 ราย","ข่าวสดออนไลน์")]
        t.annotate(rows,[],a.dup_of,NOW)
        self.assertTrue(all(not r["_tao_radar"]["related_outlets"] for r in rows))
    def test_trends_do_not_publish_or_override_floor(self):
        rows=[item("ศาลฎีกานัดชี้รับฟ้องคดีฮั้ว สว. 77 ราย","ข่าวสด")]
        t.annotate(rows,[{"term":"ศาลฎีกา ฮั้ว","news":[rows[0]["title"]]}],a.dup_of,NOW)
        self.assertEqual(rows[0]["_tao_radar"]["trend"],"ศาลฎีกา ฮั้ว")
        self.assertEqual(t.round_quota(5,75,0,5),0)
        self.assertEqual(t.round_quota(5,75,80,5),5)
    def test_real_measure_change_not_pr(self):
        rows=[item("ของขวัญปีใหม่ ปตท.ลด 1 บาทต่อลิตร","ข่าวสด")]
        t.annotate(rows,[],a.dup_of,NOW)
        self.assertFalse(rows[0]["_tao_radar"]["routine"])

class TaoPipeline(unittest.TestCase):
    def test_ranking_uses_real_radar_but_keeps_floor(self):
        now=time.time()
        rows=[dict(item("กระทรวงแจก 8 ของขวัญปีใหม่ 2570","A"),id="a",summary="พิธีประชาสัมพันธ์",ts=now-60,google=False),
              dict(item("ศาลฎีกานัดชี้รับฟ้องคดีฮั้ว สว. 77 ราย","B"),id="b",summary="นัดอ่านคำสั่ง",ts=now-120,google=False)]
        page={"name":"Tao","id":"tao-test","tao_social_focus":True,"quality_recovery":True,"min_interest":7,"interest_focus":"ข่าวสังคม"}
        def judge(prompt,cfg,raw=False):
            self.assertIn("สรุป: นัดอ่านคำสั่ง",prompt)
            return '{"scores":[{"n":0,"s":8,"k":""},{"n":1,"s":4,"k":""}]}'
        with patch.object(a.feeds,"trends",return_value=[]),patch.object(a.qg,"get",return_value=None),patch.object(a.qg,"put"),patch.object(a,"ai_gemini",side_effect=judge) as mock:
            out=a.rank_items(rows,page,{}, {})
        self.assertEqual([i["id"] for i in out],["b"])
        self.assertEqual(mock.call_count,1)
    def test_scope_only_tao_config(self):
        from pathlib import Path
        cfg=yaml.safe_load(Path("config.yaml").read_text())
        pages=cfg["pages"]
        self.assertTrue(pages["533904023765526"]["tao_social_focus"])
        self.assertFalse(pages["498481313357999"].get("tao_social_focus",False))
        self.assertEqual(pages["533904023765526"]["min_interest"],7)
        self.assertEqual(pages["533904023765526"]["page_target"],80)
    def test_tao_headline_rule_does_not_leak_to_windista(self):
        x={"title":"ข่าวใหม่","summary":"หลักฐาน","source":"A"}
        c={"name":"Tao","tao_social_focus":True}
        self.assertIn("สำหรับเต่า:",a.build_prompt(x,"เนื้อหา",c))
        self.assertNotIn("สำหรับเต่า:",a.build_prompt(x,"เนื้อหา",{"name":"Windista"}))

if __name__=="__main__":unittest.main()

class TaoPortraitTests(unittest.TestCase):
    def test_tao_real_photo_and_text_dimensions(self):
        from PIL import Image,ImageDraw
        import io
        page={"id":"533904023765526","name":"เต่าติดเทอร์โบ","card_style":"thai_news","photo_credit":True,"labels":True}
        for wh in [(1600,900),(900,1600),(1200,1200)]:
            src=Image.new("RGB",wh,(45,45,45))
            d=ImageDraw.Draw(src)
            d.rectangle((0,wh[1]//4,wh[0]//10,wh[1]//2),fill=(240,10,20))
            d.rectangle((wh[0]*9//10,0,wh[0]-1,wh[1]),fill=(10,240,30))
            with patch.object(a,"fit_photo",side_effect=AssertionError("crop path called")):
                out=Image.open(io.BytesIO(a.make_photo_card("ข่าวทดสอบ ภาพเต็มไม่ครอป","ทดสอบ",src,{},page)))
            self.assertEqual(out.size,(1080,1350))
        self.assertEqual(a.portrait_canvas(src).size,(1080,1350))
        self.assertEqual(Image.open(io.BytesIO(a.make_card("ข่าวทดสอบ","ทดสอบ",{},page))).size,(1080,1350))
    def test_tao_photo_does_not_crop_to_fit(self):
        from PIL import Image
        src=Image.new("RGB",(1600,900))
        item={"link":"https://example.test/news","media":"https://example.test/photo.jpg","_crop":(.2,0,.8,1)}
        page={"card_style":"thai_news","photo_crop":"portrait"}
        with patch.object(a,"fetch_article"),patch.object(a,"download_image",return_value=src),patch.object(a,"photo_looks_good",return_value=True),patch.object(a,"portrait_crop",side_effect=AssertionError("crop called")):
            self.assertIs(a.get_photo(item,page_cfg=page),src)

class FreshNewsRecoveryTests(unittest.TestCase):
    def test_new_court_outcome_not_duplicate_of_hearing(self):
        old="ศาลฎีกาแผนกคดีเลือกตั้งนัดเปิดห้องพิจารณาคดีเพื่อแจ้งคำสั่งคดีฮั้ว สว."
        new="ศาลฎีกาฯ รับคำร้อง คดีฮั้ว สว. 77 ราย ส่งผล 25 สว.หยุดปฏิบัติหน้าที่"
        preview="จับตา ศาลฎีกาฯ จะรับคำร้องคดีฮั้ว สว. หรือไม่"
        self.assertTrue(a.material_stage_change(new,old))
        self.assertFalse(a.material_stage_change(preview,old))
        self.assertFalse(a.material_stage_change(new,new))
        denied="ศาลฎีกาฯ ไม่รับคำร้องคดีฮั้ว สว."
        self.assertEqual(a.legal_milestone(denied),"senate-election:dismissed")
        self.assertTrue(a.material_stage_change(denied,old))
        self.assertFalse(a.same_rank_group({"title":new},{"title":denied},"case","case"))
        rows=[{"id":"result","title":new,"summary":"confirmed result"}]
        with patch.object(a.qg,"get",return_value=None),patch.object(a.qg,"put") as put,patch.object(a,"ai_gemini",return_value='{"duplicates":[{"n":0,"p":0}]}'):
            self.assertEqual(a.drop_known_stories(rows,{"id":"t"},{},[old]),rows)
            put.assert_not_called()
            self.assertEqual(a.drop_known_stories(rows,{"id":"t"},{},[new]),[])
    def test_ranked_same_event_sources_preserved_and_different_stage_not_merged(self):
        old={"id":"old","title":"ศาลฎีกานัดชี้รับคำร้อง 77 ราย คดีฮั้ว สว. ลุ้นหยุดปฏิบัติหน้าที่"}
        one={"id":"1","title":"ด่วน ศาลฎีกาฯ รับคำร้องคดีฮั้ว สว. 77 คน 25 สว.หยุดปฏิบัติหน้าที่"}
        two={"id":"2","title":"ศาลฎีกาฯ รับคำร้อง คดีฮั้ว สว. ส่งผล 25 สว.หยุดปฏิบัติหน้าที่ทันที"}
        other={"id":"3","title":"ปตท. ลดราคาน้ำมัน 1 บาทต่อ ลิตร"}
        out=a.group_ranked_sources([(10,0,one),(9,1,two),(8,2,old),(7,3,other)],{},7)
        self.assertEqual([x[2]["id"] for x in out],["1","old","3"])
        self.assertEqual(one["_extra"],[two])
    def test_actual_portrait_safe_face_not_rejected(self):
        from PIL import Image
        # Actual portrait with an unobstructed face passes; a wide source
        # cannot be selected for Windista even if the face itself fits.
        im=Image.new("RGB",(1080,1350))
        self.assertTrue(a.rendered_face_safe(im,{"card_style":"windista_x"},.45,True))
        self.assertTrue(a.rendered_face_safe(im,{"card_style":"thai_news"},.45,True))
        self.assertFalse(a.rendered_face_safe(Image.new("RGB",(1600,900)),{"card_style":"windista_x"},.4,True))
        self.assertFalse(a.rendered_face_safe(im,{"card_style":"windista_x"},.78,True))
        self.assertFalse(a.rendered_face_safe(Image.new("RGB",(900,1600)),{"card_style":"thai_news"},.98,True))
    def test_review_budget_is_enforced_before_uncached_vision_call(self):
        import os
        from PIL import Image
        page={"card_style":"thai_news","_photo_review_limit":4,"_photo_story_limit":2}
        with patch.dict(os.environ,{"GEMINI_API_KEY":"test"}),patch.object(a,"PHOTO_AI_CALLS",2),patch.object(a.qg,"get",return_value=None),patch.object(a,"vision_json",side_effect=AssertionError("vision called beyond story limit")):
            self.assertFalse(a.photo_looks_good(Image.new("RGB",(900,900)),{"title":"ข่าวทั่วไป"},page))
