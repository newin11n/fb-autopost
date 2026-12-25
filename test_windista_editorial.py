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
                if mode=="side" and face:
                    self.assertGreaterEqual(x+w*face[0], 470)
    def test_edge_to_edge_no_frame(self):
        for width,height,face in [(1500,1702,(.44,.70)),(1920,1080,(.3,.7)),(900,1500,(.5,.8))]:
            mode,(x,y,w,h)=photo_geometry(width,height,face)
            self.assertEqual(y,0)
            self.assertAlmostEqual(x+w,W)
            self.assertAlmostEqual(w/h,width/height)
            markup=editorial_html("/tmp/test.jpg",width,height,"หัวข่าว",face=face)
            self.assertNotIn("box-shadow:0 2px 50px",markup)
            self.assertIn("class=\"veil\"",markup)
    def test_markup_escape_and_line(self):
        r=_rich("<img>[มาดริด]|ลาลีกา","มาดริด")
        self.assertIn("&lt;img&gt;",r)
        self.assertIn("<em>มาดริด</em>",r)
        self.assertIn("<br>",r)
        self.assertIn('class="nowrap">ลาลีกา',r)
        self.assertNotIn("<img>",r)
    def test_only_attributed_quote(self):
        head=editorial_html('/tmp/test.jpg',900,1500,'ข่าวทดสอบ','REPORT')
        quote=editorial_html('/tmp/test.jpg',900,1500,'คำทดสอบ','QUOTE',speaker='ผู้พูด')
        self.assertNotIn('<div class="quote">“</div>',head)
        self.assertIn('<div class="quote">“</div>',quote)
        self.assertIn('object-fit:contain',head)
if __name__=='__main__': unittest.main()
