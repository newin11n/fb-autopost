import unittest
from windista_editorial import W, H, photo_geometry, editorial_html, _rich
class EditorialTests(unittest.TestCase):
    def test_portrait_and_landscape_no_crop(self):
        for wh in [(900,2100),(1400,1965),(1080,1350),(1800,1013),(1800,500),(550,650),(4000,4000)]:
            for face in [None,(.1,.5),(.35,.7),(.65,.85)]:
                mode,(x,y,w,h)=photo_geometry(*wh,face)
                self.assertGreaterEqual(x,0)
                self.assertGreaterEqual(y,0)
                self.assertLessEqual(x+w,W+.001)
                self.assertLessEqual(y+h,H+.001)
                self.assertAlmostEqual(w/h,wh[0]/wh[1],places=6)
                self.assertEqual(mode,"wide")
                self.assertAlmostEqual(x,(W-w)/2)
    def test_edge_to_edge_no_frame(self):
        for width,height,face in [(1500,1702,(.44,.70)),(1920,1080,(.3,.7)),(900,1500,(.5,.8))]:
            mode,(x,y,w,h)=photo_geometry(width,height,face)
            self.assertGreaterEqual(y,0)
            self.assertLessEqual(x+w,W+.001)
            self.assertAlmostEqual(w/h,width/height)
            markup=editorial_html("/tmp/test.jpg",width,height,"หัวข่าว",face=face)
            self.assertNotIn("box-shadow:0 2px 50px",markup)
            self.assertIn("object-fit:contain",markup)
            self.assertEqual(mode,"wide")
            self.assertIn("class=\"veil\"",markup)
            self.assertIn("backdrop-filter:blur(27px)",markup)
    def test_markup_escape_and_line(self):
        r=_rich("<img>[มาดริด]|ลาลีกา","มาดริด")
        self.assertIn("&lt;img&gt;",r)
        self.assertIn("<em>มาดริด</em>",r)
        self.assertIn("<br>",r)
        self.assertIn('class="nowrap">ลาลีกา',r)
        self.assertNotIn("<img>",r)
    def test_thai_words_do_not_split(self):
        r=_rich("กามาวิงก้า ไม่ได้มีไว้ขาย ราชันชุดขาว และ มูรินโญ่ ยังคงเชื่อมั่นในตัวเขาแบบเต็มร้อย")
        self.assertIn('class="nowrap">และ มูรินโญ่</span>',r)
        self.assertIn('class="nowrap">ยังคงเชื่อมั่นในตัวเขาแบบเต็มร้อย</span>',r)
        r=_rich("ฆาโคโบ รามอน สนใจย้ายไป พรีเมียร์ลีก แต่ เรอัล มาดริด มีไพ่ตายสำคัญ",
                ["ฆาโคโบ รามอน","พรีเมียร์ลีก"])
        self.assertIn('class="nowrap"><em>พรีเมียร์ลีก</em></span>',r)
        self.assertIn('class="nowrap"><em>ฆาโคโบ รามอน</em></span>',r)
        self.assertIn('class="nowrap">แต่ เรอัล มาดริด</span>',r)
        self.assertNotIn("<br>",_rich("พรีเมียร์ลีก มูริน|โญ่"))
    def test_highlight_inside_word_still_indivisible(self):
        r=_rich("พรีเมียร์ลีก",["ลีก"])
        self.assertEqual(r,'<span class="nowrap">พรีเมียร์<em>ลีก</em></span>')
    def test_actual_long_headlines_render(self):
        from PIL import Image
        from windista_editorial import render
        h1="กามาวิงก้า ไม่ได้มีไว้ขาย ราชันชุดขาว และ มูรินโญ่ ยังคงเชื่อมั่นในตัวเขาแบบเต็มร้อย"
        h2="ฆาโคโบ รามอน สนใจย้ายไป พรีเมียร์ลีก แต่ เรอัล มาดริด มีไพ่ตายสำคัญ"
        for h in (h1,h2):
            self.assertGreater(len(render(Image.new("RGB",(1500,1028)),h)),10000)
    def test_only_attributed_quote(self):
        head=editorial_html('/tmp/test.jpg',900,1500,'ข่าวทดสอบ','REPORT')
        quote=editorial_html('/tmp/test.jpg',900,1500,'คำทดสอบ','QUOTE',speaker='ผู้พูด')
        self.assertNotIn('<div class="quote">“</div>',head)
        self.assertIn('<div class="quote">“</div>',quote)
        self.assertIn('object-fit:contain',head)
    def test_wrong_season_blocked_before_composing(self):
        from windista_editorial import validate_subject_season
        good=[{"name":"Player","season":"2026/27","season_qa":True}]
        validate_subject_season(good,"2026/27",historical=True)
        with self.assertRaises(ValueError):validate_subject_season(good,"2025/26",historical=True)
        with self.assertRaises(ValueError):validate_subject_season(good,None,historical=True)
        with self.assertRaises(ValueError):validate_subject_season(good,"1900/01")
        good[0]["season_qa"]=False
        with self.assertRaises(ValueError):validate_subject_season(good,"2026/27",historical=True)
    def test_analysis_rejects_missing_qc_and_unrelated_opaque_image(self):
        from windista_editorial import analysis_scene
        import tempfile
        from PIL import Image,ImageDraw
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            items=[]
            for i,color in enumerate(("red","green","blue")):
                p=Path(tmp)/f"{i}.png"
                im=Image.new("RGBA",(180,340)); ImageDraw.Draw(im).ellipse((20,10,160,340),fill=color);im.save(p)
                items.append({"path":str(p),"name":f"player-{i}","source":"https://example.test/verified","cutout_qa":True})
            out=analysis_scene(items)
            self.assertEqual(out.width,1080)
            self.assertGreaterEqual(out.height,610)
            self.assertEqual(out.height,1120)
            self.assertEqual(out.mode,"RGB")
            with self.assertRaises(ValueError):analysis_scene(items[:1])
            items[0]["cutout_qa"]=False
            with self.assertRaises(ValueError):analysis_scene(items)
            items[0]["cutout_qa"]=True
            Image.new("RGB",(180,340),"red").save(items[0]["path"])
            with self.assertRaises(ValueError):analysis_scene(items)
if __name__=='__main__': unittest.main()
