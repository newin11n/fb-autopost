import json,unittest
from unittest.mock import patch
import autopost as a

def it(n,src,**k): return dict({"id":n,"title":"ข่าว "+n,"link":"http://x.invalid/"+n,"media":"","source":src,"google":False,"summary":"","ts":1},**k)

class Finder(unittest.TestCase):
    def test_map_ignores_same_outlet_bad_numbers_and_google(self):
        items=[it("a","A"),it("g","G",google=True)]; pool=[it("a","A"),it("b","B"),it("a2","A")]
        ans=json.dumps({"same":[{"n":0,"p":[0,1,2,99,"1"]},{"n":7,"p":[1]}]})
        with patch.object(a,"ai_gemini",return_value=ans): m=a.same_story_map(items,pool,{})
        self.assertEqual({k:[p["id"] for p in v] for k,v in m.items()},{"a":["b"]})
    def test_ai_failure_means_no_borrowing(self):
        with patch.object(a,"ai_gemini",side_effect=RuntimeError("503")): self.assertEqual(a.same_story_map([it("a","A")],[it("b","B"),it("c","C")],{}),{})
    def test_borrow_checks_against_own_title_and_keeps_text(self):
        i=it("a","A",_text="เนื้อเดิม",_photo=None,_face=(0,1)); seen=[]
        def gp(o,page_cfg=None):
            seen.append(o["title"])
            if o["source"]=="C": o["_photo"]="IMG"; o["_face_bottom"]=.4; return "IMG"
        with patch.object(a,"get_photo",side_effect=gp): self.assertTrue(a.borrow_photo(i,[it("b","B"),it("c","C")],{}))
        self.assertEqual(seen,["ข่าว a"]*2); self.assertEqual((i["_photo"],i["_photo_source"],i["_text"],i["source"]),("IMG","C","เนื้อเดิม","A")); self.assertNotIn("_face",i)
    def test_borrow_none(self):
        i=it("a","A",_photo=None)
        with patch.object(a,"get_photo",return_value=None) as g: self.assertFalse(a.borrow_photo(i,[it(str(n),"B") for n in range(5)],{}))
        self.assertEqual(g.call_count,2); self.assertNotIn("_photo_source",i)
    def test_google_cannot_crowd_out_direct(self):
        items=[it("g%d"%n,"G",google=True) for n in range(80)]+[it("d%d"%n,"D") for n in range(20)]; got={}
        def ai(p,c,raw=False):
            got["n"]=p.count("ข่าว d"); return '{"scores":[]}'
        with patch.object(a,"ai_gemini",side_effect=ai),patch.object(a.qg,"get",return_value=None): a.rank_items(items,{"name":"x","interest_focus":"f","quality_recovery":True},{})
        self.assertEqual(got["n"],20)
class CardCheck(unittest.TestCase):
    def run_qc(self,**flag):
        import io
        from PIL import Image
        b=io.BytesIO(); Image.new("RGB",(1080,1350)).save(b,"JPEG"); seen={}
        keys=["ghost_text","other_logo","face_covered","head_cut","foreign_text","weak","text_wrong","text_overlap"]
        def vj(m,buf,prompt,key,req): seen["p"]=prompt; return dict(dict.fromkeys(keys,False),**flag)
        with patch.dict(a.os.environ,{"GEMINI_API_KEY":"x"}),patch.object(a,"vision_json",side_effect=vj): r=a.card_qc(b.getvalue(),{"card_style":"windista_x"},"h")
        return r,seen["p"]
    def test_shirt_sponsor_explained_but_ghost_text_still_blocks(self):
        (ok,_),p=self.run_qc(); self.assertTrue(ok); self.assertIn("Emirates FLY BETTER",p)
        (ok,why),_=self.run_qc(ghost_text=True); self.assertFalse(ok); self.assertIn("ghost_text",why)

class Scope(unittest.TestCase):
    def test_youth_section_blocked(self):
        w=next(p for p in a.load_config()["pages"].values() if p.get("card_style")=="windista_x")
        self.assertFalse(a.keep(it("x","B",link="https://www.bernabeudigital.com/cantera/a"),w))
        self.assertTrue(a.keep(it("x","B",link="https://www.bernabeudigital.com/noticias/a"),w))
if __name__=="__main__": unittest.main()
