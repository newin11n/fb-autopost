import io,json,os,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
from datetime import datetime,timezone
import autopost as a
import quota_guard as q

class Response:
    status_code=429
    headers={}
    text=""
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

class Reply:
    def __init__(self,code,text="ok"): self.status_code=code;self.text=text;self.headers={}
    def json(self): return {"candidates":[{"content":{"parts":[{"text":self.text}]}}]} if self.status_code==200 else {"error":{"details":[]}}

class WaitTests(unittest.TestCase):
    CFG={"gemini_model":"m1","gemini_fallback_models":["m2"]}
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.now=[1e9];self.slept=[]
        def sleep(s): self.slept.append(s);self.now[0]+=s
        self.ps=[patch.object(q,"PATH",Path(self.tmp.name)/"c.json"),patch.object(q.time,"time",lambda:self.now[0]),
                 patch.object(q.time,"sleep",sleep),patch.dict(os.environ,{"GEMINI_API_KEY":"test"})]
        for p in self.ps: p.start()
        q._data={};q._cooldowns={};q._busy.clear();q._last_call.clear();q._wait_left=0;q._wait_deadline=0;q._waited=0
    def tearDown(self):
        for p in reversed(self.ps): p.stop()
        q._cooldowns={};q._busy.clear();q._last_call.clear();q._wait_left=0;q._waited=0;self.tmp.cleanup()
    def ask(self,replies):
        with patch.object(a.requests,"post",side_effect=replies) as h:
            try: return a.ai_gemini("p",self.CFG,raw=True),h.call_count
            except RuntimeError as e: return e,h.call_count
    def test_busy_models_are_waited_out(self):
        q.allow_waiting(420,840)
        out,n=self.ask([Reply(503),Reply(503),Reply(200)])
        self.assertEqual((out,n),("ok",3)); self.assertTrue(30<=sum(self.slept)<=40)
    def test_no_waiting_by_default(self):
        out,n=self.ask([Reply(503),Reply(503)])
        self.assertIsInstance(out,RuntimeError);self.assertEqual((n,self.slept),(2,[]))
    def test_daily_quota_is_not_waited_for(self):
        q.allow_waiting(420,840)
        out,n=self.ask([Response(),Response()])
        self.assertIsInstance(out,RuntimeError);self.assertEqual((n,self.slept),(2,[]))
    def test_total_wait_is_capped(self):
        q.allow_waiting(420,840)
        for _ in range(30): self.ask([Reply(503)]*50)
        self.assertLessEqual(sum(self.slept),420)
    def test_no_wait_after_deadline(self):
        q.allow_waiting(420,840);self.now[0]+=841
        out,n=self.ask([Reply(503),Reply(503)])
        self.assertIsInstance(out,RuntimeError);self.assertEqual(self.slept,[])
    def test_calls_are_spaced(self):
        q.allow_waiting(420,840)
        for _ in range(3): self.ask([Reply(200)])
        self.assertAlmostEqual(sum(self.slept),2*q.MIN_GAP,places=3)
    def test_timeout_rests_only_that_model(self):
        q.allow_waiting(420,840)
        self.assertEqual(self.ask([a.requests.Timeout(),Reply(200)]),("ok",2))
        self.assertTrue(q.blocked("m1"));self.assertIsNone(q.blocked("m2"))

class KnownStoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.p=patch.object(q,"PATH",Path(self.tmp.name)/"c.json");self.p.start();q._data={}
        self.items=[{"id":x,"title":x,"summary":"s"} for x in "abc"];self.page={"id":"1","name":"t"}
    def tearDown(self): self.p.stop();self.tmp.cleanup();q._data={}
    def run_it(self,reply,heads=("h0","h1")):
        with patch.object(a,"ai_gemini",**reply) as g:
            return [i["id"] for i in a.drop_known_stories(self.items,self.page,{},list(heads))],g.call_count
    def test_drops_only_cited_duplicates_and_remembers(self):
        self.assertEqual(self.run_it({"return_value":'{"duplicates":[{"n":1,"p":0},{"n":2,"p":9},{"n":7,"p":0}]}'}),(["a","c"],1))
        self.assertEqual(self.run_it({"return_value":'{"duplicates":[]}'}),(["a","c"],1))
    def test_failure_or_no_posts_keeps_everything(self):
        self.assertEqual(self.run_it({"side_effect":RuntimeError("503")})[0],["a","b","c"])
        self.assertEqual(self.run_it({"return_value":"not json"})[0],["a","b","c"])
        self.assertEqual(self.run_it({"return_value":"x"},heads=()),(["a","b","c"],0))
    def test_page_order_alternates(self):
        self.assertEqual([a.page_order(["t","w"],h) for h in (8,9)],[["t","w"],["w","t"]])

if __name__=="__main__":unittest.main()
