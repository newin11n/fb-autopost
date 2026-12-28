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
        for width,height,face in [(1400,1830,(.44,.70)),(1080,1350,(.3,.7)),(1100,1350,(.5,.8))]:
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
    def test_full_photo_45_uses_entire_canvas(self):
        from windista_editorial import photo_layout_priority, panel_top
        self.assertEqual(photo_geometry(1080,1350)[1],(0,0,1080,1350))
        self.assertEqual(photo_layout_priority(1080,1350),3)
        self.assertEqual(photo_layout_priority(1200,820),0)
        self.assertEqual(photo_layout_priority(1080,720),0)
        self.assertEqual(photo_layout_priority(1400,1830),3)
        self.assertEqual(photo_layout_priority(1000,1000),0)
        self.assertEqual(photo_layout_priority(1920,1080),0)
        self.assertEqual(panel_top(1080,1350),842)
        self.assertEqual(panel_top(1400,1830),842)
        with self.assertRaises(RuntimeError):editorial_html("/tmp/test.jpg",1200,820,"ข่าวทดสอบ")

    def test_new_quote_layout_with_3_semantic_lines(self):
        from PIL import Image
        from windista_editorial import render
        text="[วินิซิอุส]|ไม่มีอะไรต้องพิสูจน์|เขาจะกลับสู่ฟอร์มที่ดีที่สุด"
        actual=render(Image.new("RGB",(1080,1350)),text,label="QUOTE",speaker="ราอูล อาเซนซิโอ")
        self.assertGreater(len(actual),10000)

    def test_long_headline_must_shorten_not_shrink_to_tiny_type(self):
        from PIL import Image
        from windista_editorial import render
        text="กามาวิงก้า ไม่ได้มีไว้ขาย ราชันชุดขาว และ มูรินโญ่ ยังคงเชื่อมั่นในตัวเขาแบบเต็มร้อย"
        with self.assertRaises(RuntimeError):
            render(Image.new("RGB",(1080,1350)),text)
        with self.assertRaises(RuntimeError):
            render(Image.new("RGB",(1920,1080)),"ข่าวสั้นทดสอบ")

    def test_only_attributed_quote(self):
        head=editorial_html('/tmp/test.jpg',1080,1350,'ข่าวทดสอบ','REPORT')
        quote=editorial_html('/tmp/test.jpg',1080,1350,'คำทดสอบ','QUOTE',speaker='ผู้พูด')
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
    def test_archive_exception_requires_current_year_date_reason_and_caption_disclosure(self):
        from datetime import datetime
        from windista_editorial import validate_subject_season
        if datetime.now().year!=2026 or datetime.now().month<7:
            self.skipTest("Concrete current-year Asencio archive regression applies in 2026/27")
        disclosure="ภาพประกอบ ราอูล อาเซนซิโอ จาก 17 มกราคม 2026"
        subject={"name":"ราอูล อาเซนซิโอ","season":"2025/26","season_qa":True,
                 "photo_date":"2026-01-17","archive_qa":True,"archive_reason":"บาดเจ็บไม่มีภาพลงเล่นฤดูกาลปัจจุบัน",
                 "archive_disclosure":disclosure}
        validate_subject_season([subject],"2026/27",caption=disclosure)
        with self.assertRaises(ValueError):validate_subject_season([subject],"2026/27")
        with self.assertRaises(ValueError):validate_subject_season([dict(subject,archive_qa=False)],"2026/27",caption=disclosure)
        with self.assertRaises(ValueError):validate_subject_season([dict(subject,photo_date="2025-01-17")],"2026/27",caption=disclosure)
        with self.assertRaises(ValueError):validate_subject_season([dict(subject,archive_reason="")],"2026/27",caption=disclosure)

    def test_analysis_rejects_missing_qc_and_unrelated_opaque_image(self):
        from windista_editorial import analysis_scene
        import tempfile,hashlib
        from PIL import Image,ImageDraw
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            items=[]
            for i,color in enumerate(("red","green","blue")):
                p=Path(tmp)/f"{i}.png"
                im=Image.new("RGBA",(180,340)); ImageDraw.Draw(im).ellipse((20,10,160,340),fill=color);im.save(p)
                items.append({"path":str(p),"name":f"player-{i}","source":"https://example.test/verified","cutout_qa":True,"pose_qa":True,"cutout_review":dict.fromkeys(("native_100","edges_200","source_compared","hair_arms_kit_intact","no_halo","no_holes_or_fragments","light_and_dark_backgrounds"),True)})
                items[-1]["cutout_review"].update({"notes":"synthetic fixture only","sha256":hashlib.sha256(p.read_bytes()).hexdigest()})
            out=analysis_scene(items)
            self.assertEqual(out.width,1080)
            self.assertGreaterEqual(out.height,610)
            self.assertEqual(out.height,1350)
            self.assertEqual(out.mode,"RGB")
            with self.assertRaises(ValueError):analysis_scene(items[:1])
            items[0]["pose_qa"]=False
            with self.assertRaises(ValueError):analysis_scene(items)
            items[0]["pose_qa"]=True
            items[0]["cutout_qa"]=False
            with self.assertRaises(ValueError):analysis_scene(items)
            items[0]["cutout_qa"]=True
            removed=items[0].pop("cutout_review")
            with self.assertRaises(ValueError):analysis_scene(items)
            items[0]["cutout_review"]=removed
            items[0]["cutout_review"]["edges_200"]=False
            with self.assertRaises(ValueError):analysis_scene(items)
            items[0]["cutout_review"]["edges_200"]=True
            Image.new("RGB",(180,340),"red").save(items[0]["path"])
            with self.assertRaises(ValueError):analysis_scene(items)
if __name__=='__main__': unittest.main()
