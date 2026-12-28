import io, unittest
from unittest.mock import patch
from PIL import Image
import autopost as ap

class PipelineTests(unittest.TestCase):
    def test_get_photo_ignores_stale_portrait_and_crop(self):
        im=Image.new('RGB',(1200,674),'red')
        item={'link':'https://example.test/story','media':'https://example.test/photo.jpg','_crop':(.2,0,.8,1)}
        page={'card_style':'windista_x','photo_crop':'portrait'}
        with patch.object(ap,'fetch_article'), patch.object(ap,'download_image',return_value=im), patch.object(ap,'photo_looks_good',return_value=True), patch.object(ap,'portrait_crop',side_effect=AssertionError('crop called')):
            actual=ap.get_photo(item,page_cfg=page)
        self.assertIs(actual,im)
        self.assertTrue(item['_photo_uncropped'])
    def test_cached_crop_reloaded(self):
        im=Image.new('RGB',(1200,674),'red')
        item={'link':'https://example.test/story','media':'https://example.test/photo.jpg','_photo':Image.new('RGB',(500,600))}
        with patch.object(ap,'fetch_article'), patch.object(ap,'download_image',return_value=im), patch.object(ap,'photo_looks_good',return_value=True):
            self.assertIs(ap.get_photo(item,page_cfg={'card_style':'windista_x'}),im)
    def test_render_entry_bypasses_legacy_crop(self):
        im=Image.new('RGB',(1200,674),'blue')
        item={'source':'test','_photo':im,'_photo_uncropped':True}
        page={'card_style':'windista_x','photo_crop':'portrait'}
        with patch.object(ap,'fit_photo',side_effect=AssertionError('legacy crop')), patch.object(ap,'exact_45',side_effect=AssertionError('legacy crop')), patch.object(ap.editorial,'render',return_value=b'FULL') as r:
            self.assertEqual(ap.render_card({'headline':'ข่าวทดสอบ'},item,{},page),b'FULL')
            self.assertIs(r.call_args.args[0],im)
    def test_no_text_fallback(self):
        with patch.object(ap,'get_photo',return_value=None):
            with self.assertRaises(RuntimeError):
                ap.render_card({'headline':'ข่าวทดสอบ'},{'source':'test'},{},{'card_style':'windista_x'})
    def test_analysis_requires_named_cutouts(self):
        page={'card_style':'windista_x'}
        post={'headline':'ถ้าโอลิเซ่มา ใครต้องหลีกทาง?', 'label':'ANALYSIS','people':['Olise','Rodrygo'],'story_season':'2026/27','historical':True}
        with patch.object(ap,'get_photo',side_effect=AssertionError("must not fall back to unrelated photo")):
            with self.assertRaises(RuntimeError): ap.render_card(post,{'source':'test'}, {}, page)
            post['subjects']=[{'name':'Olise','season':'2026/27','season_qa':True},{'name':'Rodrygo','season':'2026/27','season_qa':True}]
            im=Image.new('RGB',(1080,610))
            with patch.object(ap.editorial,'analysis_scene',return_value=im), patch.object(ap.editorial,'render',return_value=b'ANALYSIS') as r:
                self.assertEqual(ap.render_card(post,{'source':'test'}, {}, page),b'ANALYSIS')
                self.assertEqual(r.call_args.kwargs['label'],'ANALYSIS')
                self.assertIs(r.call_args.args[0],im)
    def test_real_render_preserves_both_edges(self):
        from PIL import ImageDraw
        im=Image.new('RGB',(1200,674),(35,35,35))
        d=ImageDraw.Draw(im)
        d.rectangle((0,150,105,360),fill=(230,20,20))
        d.rectangle((1095,150,1199,360),fill=(20,220,40))
        item={'source':'test','_photo':im,'_photo_uncropped':True}
        out=Image.open(io.BytesIO(ap.render_card({'headline':'ข่าวทดสอบ'},item,{}, {'card_style':'windista_x'})))
        self.assertEqual(out.size,(2048,1492))
        left=out.getpixel((50,400)); right=out.getpixel((1998,400))
        self.assertGreater(left[0],180)
        self.assertGreater(right[1],180)
if __name__=='__main__': unittest.main()
