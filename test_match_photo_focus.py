import unittest
from unittest.mock import patch
from PIL import Image
import autopost as a

class TestMatchPhotoFocus(unittest.TestCase):
    def test_prioritise_focal_team(self):
        self.assertEqual(a.match_photo_focus({'title':'Hull City vs Liverpool: 1-1 draw'},{'card_style':'thai_news'}),'ลิเวอร์พูล')
        self.assertEqual(a.match_photo_focus({'title':'หงส์นำก่อน ฮัลล์ฉกแต้ม 1–1'},{'card_style':'thai_news'}),'ลิเวอร์พูล')
        self.assertEqual(a.match_photo_focus({'title':'Real Madrid vs Alaves'},{'card_style':'windista_x'}),'เรอัล มาดริด')
        self.assertEqual(a.match_photo_focus({'title':'ข่าวประชุมวาระใหม่'},{'card_style':'thai_news'}),'')
    def test_opponent_only_rejected(self):
        item={'title':'Hull City vs Liverpool 1-1'}
        p={'card_style':'thai_news'}
        base={'relevant':True,'photo':True,'text_overlay':False,'text_bottom':False,'watermark':False,'head_cut':False,'collage':False,'bottom_clear':True,'score':8,'face_bottom':0.3}
        def decision(flag):
            with patch.dict(a.os.environ,{'GEMINI_API_KEY':'test'}),patch.object(a,'vision_json',return_value=dict(base,match_team_focus_ok=flag)),patch.object(a.qg,'get',return_value=None):
                return a.photo_looks_good(Image.new('RGB',(900,600)),dict(item),p)
        self.assertFalse(decision(False));self.assertTrue(decision(True))
        self.assertFalse(decision(None))
if __name__=='__main__': unittest.main()
