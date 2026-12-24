import contextlib,io,unittest
from unittest.mock import patch
import autopost as a

class Story(unittest.TestCase):
    def test_both_pages_on(self):
        self.assertTrue(all(p.get("share_story") is True for p in a.load_config()["pages"].values()))
    def test_uploads_unpublished_then_story(self):
        with patch.object(a.requests,"post") as post,patch.object(a,"fb_check",side_effect=[{"id":"7"},{"post_id":"9"}]):
            a.share_to_story({"share_story":True},"P","tok",b"\xff\xd8x")
        (u1,),k1=post.call_args_list[0]; (u2,),k2=post.call_args_list[1]
        self.assertTrue(u1.endswith("P/photos"));self.assertEqual(k1["data"]["published"],"false")
        self.assertTrue(u2.endswith("P/photo_stories"));self.assertEqual(k2["data"]["photo_id"],"7")
    def test_failure_is_harmless_and_hides_token(self):
        out=io.StringIO()
        with patch.object(a,"post_story",side_effect=RuntimeError("bad url?access_token=SECRET")),contextlib.redirect_stdout(out):
            a.share_to_story({},"P","SECRET",b"x")
        self.assertNotIn("SECRET",out.getvalue())
    def test_off(self):
        with patch.object(a,"post_story") as s: a.share_to_story({"share_story":False},"P","t",b"x"); s.assert_not_called()
if __name__=="__main__":unittest.main()
