import io,json,os,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
from datetime import datetime,timezone
import autopost as a
import quota_guard as q

class Response:
    status_code=429
    headers={}
    def json(self):
        return {"error":{"details":[{"violations":[{"quotaId":"GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}]}}

class CacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.paths=patch.object(q,"PATH",Path(self.tmp.name)/"cache.json")
        self.paths.start()
        q._data={};q._cooldowns={}
        self.page={"name":"test","id":"1","interest_focus":"news","quality_recovery":True,"min_interest":6}
        self.cfg={"gemini_model":"test"}
        self.items=[{"id":"a","title":"a","summary":"summary","ts":123},{"id":"b","title":"b","summary":"summary","ts":124}]
    def tearDown(self):
        self.paths.stop(); self.tmp.cleanup()
    def test_rank_only_new_pending_and_preserve_map(self):
        with patch.object(a,"ai_gemini",return_value=json.dumps({"scores":[{"n":0,"s":8,"k":""},{"n":1,"s":2,"k":""}]})) as g:
            self.assertEqual([x["id"] for x in a.rank_items(self.items,self.page,self.cfg)],["a"])
            self.assertEqual(g.call_count,1)
            self.assertEqual([x["id"] for x in a.rank_items(self.items,self.page,self.cfg)],["a"])
            self.assertEqual(g.call_count,1)
        new=[self.items[1],{"id":"c","title":"c","summary":"new","ts":125},self.items[0]]
        with patch.object(a,"ai_gemini",return_value=json.dumps({"scores":[{"n":0,"s":9,"k":""}]})) as g:
            self.assertEqual([x["id"] for x in a.rank_items(new,self.page,self.cfg)],["c","a"])
            self.assertEqual(g.call_count,1)
        changed=dict(self.items[1],summary="changed")
        with patch.object(a,"ai_gemini",return_value=json.dumps({"scores":[{"n":0,"s":9,"k":""}]})) as g:
            self.assertEqual(a.rank_items([changed],self.page,self.cfg)[0]["id"],"b")
            self.assertEqual(g.call_count,1)
    def test_rejection_fingerprint_and_live_approval(self):
        item=dict(self.items[0],_text="source text "*30)
        post={"headline":"heading","caption":"caption"}
        with patch.object(a,"ai_gemini",return_value='{"decision":"duplicate"}') as g:
            self.assertEqual(a.recovery_gate(item,post,self.page,self.cfg,["existing"]),(False,"duplicate"))
        self.assertTrue(a.unchanged_rejected(item,self.page))
        self.assertFalse(a.unchanged_rejected(dict(item,_text="new content "*30),self.page))
        self.assertFalse(a.unchanged_rejected(dict(item,title="new title"),self.page))
        with patch.object(a,"ai_gemini",return_value='{"decision":"publish"}') as g:
            self.assertEqual(a.recovery_gate(item,post,self.page,self.cfg,[]),(True,"publish"))
            self.assertEqual(a.recovery_gate(item,post,self.page,self.cfg,["new"]),(True,"publish"))
            self.assertEqual(g.call_count,2)
    def test_daily_cooldown_blocks_actual_http_and_persists(self):
        with patch.dict(os.environ,{"GEMINI_API_KEY":"test"}),patch.object(a.requests,"post",return_value=Response()) as http:
            first=a.gemini_request("test",json={},timeout=1)
            self.assertEqual(first.status_code,429)
            with self.assertRaises(a.requests.RequestException):
                a.gemini_request("test",json={},timeout=1)
            self.assertEqual(http.call_count,1)
            q._data=json.loads(q.PATH.read_text());q._cooldowns={}
            self.assertEqual(q.blocked("test"),429)
            self.assertIsNone(q.blocked("fallback"))
        with patch.dict(os.environ,{"GEMINI_API_KEY":"different"}):
            self.assertIsNone(q.blocked("test"))
    def test_vision_only_caches_complete_result(self):
        class Ok:
            status_code=200
            def __init__(self,v): self.v=v
            def json(self):return {"candidates":[{"content":{"parts":[{"text":json.dumps(self.v)}]}}]}
        buf=io.BytesIO(b"data")
        with patch.object(a,"gemini_request",return_value=Ok({"relevant":True})) as mock:
            with self.assertRaises(ValueError): a.vision_json("x",buf,"prompt","incomplete",["relevant","photo"])
            self.assertIsNone(q.get("incomplete"))
        with patch.object(a,"gemini_request",return_value=Ok({"relevant":False,"photo":True})) as mock:
            for _ in range(2): self.assertEqual(a.vision_json("x",buf,"prompt","exact",["relevant","photo"])["relevant"],False)
            self.assertEqual(mock.call_count,1)
            a.vision_json("x",buf,"prompt","changed",["relevant","photo"])
            self.assertEqual(mock.call_count,2)
    def test_expired(self):
        q.put("expired",1,ttl=-1)
        self.assertIsNone(q.get("expired"))

if __name__=="__main__":unittest.main()
