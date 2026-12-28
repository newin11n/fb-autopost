import io, unittest
from unittest.mock import patch
from PIL import Image
import autopost as ap

class PipelineTests(unittest.TestCase):
    def test_get_photo_ignores_stale_portrait_and_crop(self):
        im=Image.new('RGB',(1080,1350),'red')
        item={'link':'https://example.test/story','media':'https://example.test/photo.jpg','_crop':(.2,0,.8,1)}
        page={'card_style':'windista_x','photo_crop':'portrait'}
        with patch.object(ap,'fetch_article'), patch.object(ap,'download_image',return_value=im), patch.object(ap,'photo_looks_good',return_value=True), patch.object(ap,'portrait_crop',side_effect=AssertionError('crop called')):
            actual=ap.get_photo(item,page_cfg=page)
        self.assertIs(actual,im)
        self.assertTrue(item['_photo_uncropped'])
    def test_cached_crop_reloaded(self):
        im=Image.new('RGB',(1080,1350),'red')
        item={'link':'https://example.test/story','media':'https://example.test/photo.jpg','_photo':Image.new('RGB',(500,600))}
        with patch.object(ap,'fetch_article'), patch.object(ap,'download_image',return_value=im), patch.object(ap,'photo_looks_good',return_value=True):
            self.assertIs(ap.get_photo(item,page_cfg={'card_style':'windista_x'}),im)
    def test_render_entry_bypasses_legacy_crop(self):
        im=Image.new('RGB',(1080,1350),'blue')
        item={'source':'test','_photo':im,'_photo_uncropped':True}
        page={'card_style':'windista_x','photo_crop':'portrait'}
        with patch.object(ap,'fit_photo',side_effect=AssertionError('legacy crop')), patch.object(ap,'exact_45',side_effect=AssertionError('legacy crop')), patch.object(ap.editorial,'render',return_value=b'FULL') as r:
            self.assertEqual(ap.render_card({'headline':'ข่าวทดสอบ'},item,{},page),b'FULL')
            self.assertIs(r.call_args.args[0],im)
    def test_portrait_preferred_without_reviewing_narrow_band(self):
        wide=Image.new('RGB',(1920,1080),'red')
        portrait=Image.new('RGB',(1000,1250),'green')
        item={'link':'https://example.test/story','media':'https://example.test/wide.jpg','_imgs':['https://example.test/portrait.jpg']}
        def download(url,ref): return portrait if 'portrait' in url else wide
        page={'card_style':'windista_x','_photo_source_limit':1}
        with patch.object(ap,'fetch_article'),patch.object(ap,'download_image',side_effect=download),patch.object(ap,'photo_looks_good',return_value=True) as review:
            self.assertIs(ap.get_photo(item,page_cfg=page),portrait)
            review.assert_called_once()
            self.assertIs(review.call_args.args[0],portrait)

    def test_narrow_band_held_when_no_approved_alternate(self):
        im=Image.new('RGB',(1920,1080),'red')
        item={'link':'https://example.test/story','media':'https://example.test/wide.jpg'}
        with patch.object(ap,'fetch_article'),patch.object(ap,'download_image',return_value=im),patch.object(ap,'photo_looks_good',return_value=True) as review:
            self.assertIsNone(ap.get_photo(item,page_cfg={'card_style':'windista_x'}))
            review.assert_not_called()

    def test_expressive_alternative_beats_neutral_studio(self):
        neutral=Image.new('RGB',(1100,1350),'red')
        action=Image.new('RGB',(1050,1350),'blue')
        item={'link':'https://example.test/story','media':'https://example.test/neutral.jpg','_imgs':['https://example.test/action.jpg']}
        def download(url,ref): return action if 'action' in url else neutral
        def review(im,it,page):
            it['_pose_expressive']=im is action
            return True
        with patch.object(ap,'fetch_article'),patch.object(ap,'download_image',side_effect=download),patch.object(ap,'photo_looks_good',side_effect=review):
            self.assertIs(ap.get_photo(item,page_cfg={'card_style':'windista_x','_photo_source_limit':2}),action)

    def test_neutral_fallback_keeps_own_verified_metadata(self):
        neutral=Image.new('RGB',(1100,1350),'red')
        action=Image.new('RGB',(1050,1350),'blue')
        item={'link':'https://example.test/story','media':'https://example.test/neutral.jpg','_imgs':['https://example.test/action.jpg']}
        def download(url,ref): return action if 'action' in url else neutral
        def review(im,it,page):
            it['_pose_expressive']=im is action
            it['_face_bottom']=.3 if im is neutral else .9
            return im is neutral
        with patch.object(ap,'fetch_article'),patch.object(ap,'download_image',side_effect=download),patch.object(ap,'photo_looks_good',side_effect=review):
            self.assertIs(ap.get_photo(item,page_cfg={'card_style':'windista_x','_photo_source_limit':2}),neutral)
            self.assertEqual(item['_face_bottom'],.3)

    def test_windista_requires_verified_season(self):
        im=Image.new('RGB',(1080,1350))
        base={'relevant':True,'photo':True,'text_overlay':False,'text_bottom':False,'watermark':False,'head_cut':False,
              'collage':False,'bottom_clear':True,'score':8,'face_bottom':.3,'main_face_x':[.2,.5],'expressive_pose':True}
        for flag in (False,True,None):
            with patch.dict(ap.os.environ,{'GEMINI_API_KEY':'test'}),patch.object(ap,'vision_json',return_value=dict(base,season_match=flag)),patch.object(ap.qg,'get',return_value=None):
                self.assertIs(ap.photo_looks_good(im,{'title':'News about Asencio','link':'https://example.test/story'}, {'card_style':'windista_x'}),flag is True)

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
            im=Image.new('RGB',(1080,1350))
            with patch.object(ap.editorial,'analysis_scene',return_value=im), patch.object(ap.editorial,'render',return_value=b'ANALYSIS') as r:
                self.assertEqual(ap.render_card(post,{'source':'test'}, {}, page),b'ANALYSIS')
                self.assertEqual(r.call_args.kwargs['label'],'ANALYSIS')
                self.assertIs(r.call_args.args[0],im)
    def test_real_render_preserves_both_edges(self):
        from PIL import ImageDraw
        im=Image.new('RGB',(1080,1350),(35,35,35))
        d=ImageDraw.Draw(im)
        d.rectangle((0,150,105,360),fill=(230,20,20))
        d.rectangle((975,150,1079,360),fill=(20,220,40))
        item={'source':'test','_photo':im,'_photo_uncropped':True}
        out=Image.open(io.BytesIO(ap.render_card({'headline':'ข่าวทดสอบ'},item,{}, {'card_style':'windista_x'})))
        self.assertEqual(out.size,(1080,1350))
        left=out.getpixel((45,225)); right=out.getpixel((1035,225))
        self.assertGreater(left[0],180)
        self.assertGreater(right[1],180)
    def test_exact_leaking_three_two_and_square_held(self):
        for wh in [(1080,720),(1200,820),(1000,1000),(900,1500)]:
            im=Image.new('RGB',wh,'red')
            item={'source':'test','link':'https://example.test/story','media':'https://example.test/photo.jpg'}
            with patch.object(ap,'fetch_article'),patch.object(ap,'download_image',return_value=im),patch.object(ap,'photo_looks_good',return_value=True) as review:
                self.assertIsNone(ap.get_photo(item,page_cfg={'card_style':'windista_x'})); review.assert_not_called()
            with self.assertRaises(RuntimeError): ap.editorial.render(im,'ข่าวทดสอบ')
    def test_qc_fail_closed_no_service_or_corrupt_card(self):
        with patch.dict(ap.os.environ,{},clear=True):
            self.assertFalse(ap.card_qc(b'placeholder',{'card_style':'windista_x'})[0])
            self.assertFalse(ap.card_qc(b'placeholder',{'card_style':'thai_news'})[0])
        with patch.dict(ap.os.environ,{'GEMINI_API_KEY':'test'}):
            self.assertFalse(ap.card_qc(b'broken',{'card_style':'windista_x'})[0])
            raw=io.BytesIO();Image.new('RGB',(1200,820)).save(raw,format='PNG')
            self.assertFalse(ap.card_qc(raw.getvalue(),{'card_style':'windista_x'})[0])
if __name__=='__main__': unittest.main()
