import contextlib, tempfile, unittest, concurrent.futures, sqlite3, threading, urllib.request, urllib.error, json
from pathlib import Path
from atlas.core import Kernel,Conflict,Forbidden,digest
from atlas.evaluation import compare
from atlas.routing import Model, rank_models
from atlas.interface import serve,rpc,dispatch
from scripts.demo import demo

def spec(effect="read",deps=False):
    tasks=[dict(id="a",title="Research",instruction="Observe",kind="research",effect=effect,target="exact scope")]
    if deps: tasks.append(dict(id="b",title="Review",instruction="Check",kind="review",effect="read",depends_on=["a"]))
    return dict(goal="Goal",tasks=tasks)

class KernelTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.now=1000.; self.k=Kernel(Path(self.temp.name)/"db.sqlite",lambda:self.now)
    def tearDown(self): self.temp.cleanup()
    def create(self,effect="read",deps=False): return self.k.submit(spec(effect,deps),"key","operator")["id"]
    def approve(self,m): self.k.decide(m,"a",self.k.missions()[0]["tasks"][0]["spec_hash"],True,"operator")
    def finish(self,m,j,success=True): return self.k.finish(m,"a",j["lease"],"rakazo",success,[{"source":"fixture://source","observation":"result"}],"summary")
    def test_idempotency(self):
        m=self.create(); self.assertEqual(self.k.submit(spec(),"key","rakazo"),{"id":m,"replayed":True}); self.assertRaises(Conflict,self.k.submit,spec("change"),"key","operator")
    def test_cycles_rejected(self):
        s=spec(deps=True);s["tasks"][0]["depends_on"]=["b"];self.assertRaises(ValueError,self.k.submit,s,"key","operator")
    def test_effect_gate_and_exact_hash(self):
        m=self.create("send");self.assertIsNone(self.k.claim("rakazo","rakazo"));self.assertRaises(Forbidden,self.k.decide,m,"a","x",True,"rakazo");self.assertRaises(Conflict,self.k.decide,m,"a","x",True,"operator");self.approve(m);self.assertIsNotNone(self.k.claim("rakazo","rakazo"))
    def test_dependency_gating(self):
        m=self.create(deps=True);self.assertIsNone(self.k.claim("infinitary","infinitary"));self.finish(m,self.k.claim("rakazo","rakazo"));self.assertEqual(self.k.claim("infinitary","infinitary")["task"]["id"],"b")
    def test_denied_blocks(self):
        m=self.create("merge",True);self.k.decide(m,"a",self.k.missions()[0]["tasks"][0]["spec_hash"],False,"operator");self.assertEqual([t["status"] for t in self.k.missions()[0]["tasks"]],["denied","blocked"])
    def test_backend_isolation(self):
        m=self.create();j=self.k.claim("rakazo","rakazo");self.assertRaises(Forbidden,self.k.claim,"rakazo","infinitary");self.assertRaises(Forbidden,self.k.finish,m,"a",j["lease"],"infinitary",True,[{"source":"x","observation":"y"}],"z")
    def test_read_recovery_fences_stale_completion(self):
        m=self.create();j=self.k.claim("rakazo","rakazo",10);self.now+=11;j2=self.k.claim("rakazo","rakazo",10);self.assertEqual(j2["attempt"],2);self.assertRaises(Conflict,self.finish,m,j);self.finish(m,j2)
    def test_effect_ambiguity_no_retry(self):
        m=self.create("spend",True);self.approve(m);self.k.claim("rakazo","rakazo",10);self.now+=11;self.assertIsNone(self.k.claim("rakazo","rakazo"));self.assertEqual([t["status"] for t in self.k.missions()[0]["tasks"]],["uncertain","blocked"])
    def test_lease_renewal(self):
        m=self.create();j=self.k.claim("rakazo","rakazo",10);self.now+=5;self.k.renew(m,"a",j["lease"],"rakazo",20);self.now+=10;self.finish(m,j)
    def test_receipts_required(self):
        m=self.create();j=self.k.claim("rakazo","rakazo");self.assertRaises(ValueError,self.k.finish,m,"a",j["lease"],"rakazo",True,[],"x");self.finish(m,j);self.assertEqual(self.k.missions()[0]["tasks"][0]["result"]["evidence"][0]["verification"],"worker-reported")
    def test_concurrent_claim_one_winner(self):
        self.create();
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool: results=list(pool.map(lambda _:self.k.claim("rakazo","rakazo"),range(8)))
        self.assertEqual(sum(r is not None for r in results),1)
    def test_memory_bitemporal_and_no_agent_write(self):
        self.k.remember("Project","status","alpha","receipt A","operator");self.now+=10;self.k.remember("Project","status","beta","receipt B","operator",1005);self.assertEqual(self.k.recall("Project",1007,1004)[0]["value"],"alpha");self.assertEqual(self.k.recall("Project",1007,1010)[0]["value"],"beta");self.assertRaises(Forbidden,self.k.remember,"p","x","y","z","rakazo")
    def test_journal_tamper(self):
        self.create();self.assertTrue(self.k.audit()["valid"])
        with contextlib.closing(sqlite3.connect(self.k.path)) as db:
            with db: db.execute("UPDATE event SET actor='forged' WHERE seq=1")
        self.assertFalse(self.k.audit()["valid"])
    def test_restart(self):
        m=self.create();j=self.k.claim("rakazo","rakazo");self.k=Kernel(self.k.path,lambda:self.now);self.finish(m,j);self.assertTrue(self.k.audit()["valid"])
    def test_mcp_roles(self):
        names=[x["name"] for x in rpc(self.k,"rakazo",{"jsonrpc":"2.0","id":1,"method":"tools/list"})["result"]["tools"]];self.assertIn("claim_task",names);self.assertNotIn("decide_task",names);self.assertRaises(Forbidden,dispatch,self.k,"rakazo","decide_task",{})
    def test_eval_regression_gate(self):
        cases=[dict(id=str(i),baseline=.5,candidate=.7,baseline_safe=True,candidate_safe=True) for i in range(20)];h=digest(sorted(c["id"] for c in cases));self.assertTrue(compare(cases,"a","b",h)["eligible_for_operator_review"]);cases[0]["candidate_safe"]=False;self.assertFalse(compare(cases,"a","b",h)["eligible_for_operator_review"]);self.assertFalse(compare(cases,"a","b",h)["automatically_deployed"])
    def test_uncertain_reconciliation(self):
        m=self.create("send",True);self.approve(m);self.k.claim("rakazo","rakazo",10);self.now+=11;self.k.missions();h=self.k.missions()[0]["tasks"][0]["spec_hash"]
        self.assertRaises(Forbidden,self.k.reconcile_uncertain,m,"a",h,True,"source","verified","rakazo")
        self.assertEqual(self.k.reconcile_uncertain(m,"a",h,True,"source","verified","operator")["status"],"done");self.assertIsNone(self.k.claim("infinitary","infinitary"));self.assertTrue(self.k.audit()["valid"])
    def test_route_privacy_and_abstention(self):
        models=[Model("remote",False,True,frozenset({"code"}),10000,1,100,99,100),Model("local",True,False,frozenset({"code"}),10000,1,100,8,10)]
        self.assertEqual(rank_models(models,["code"],"restricted",100,10,1000)["selected"],"local");self.assertIsNone(rank_models(models,["vision"],"public",100,10,1000)["selected"])
    def test_route_confidence(self):
        models=[Model("lucky",True,False,frozenset({"code"}),10000,1,100,1,1),Model("proven",True,False,frozenset({"code"}),10000,1,100,90,100)]
        self.assertEqual(rank_models(models,["code"],"restricted",100,10,1000)["selected"],"proven")
    def test_demo(self): self.assertTrue(demo(self.k)["audit"]["valid"]);self.assertEqual([t["status"] for t in self.k.missions()[0]["tasks"]],["done"]*3)
    def test_http_auth_and_mcp(self):
        s=serve(self.k,{"operator":"a"*32,"rakazo":"b"*32,"infinitary":"c"*32},"127.0.0.1",0);thread=threading.Thread(target=s.serve_forever,daemon=True);thread.start()
        url=f"http://127.0.0.1:{s.server_port}"
        def post(path,body,token=None,origin=None):
            h={"Content-Type":"application/json"};
            if token: h["Authorization"]="Bearer "+token
            if origin: h["Origin"]=origin
            return urllib.request.urlopen(urllib.request.Request(url+path,data=json.dumps(body).encode(),headers=h),timeout=3)
        try:
            with self.assertRaises(urllib.error.HTTPError) as e: post("/v1/list_missions",{})
            self.assertEqual(e.exception.code,401)
            with self.assertRaises(urllib.error.HTTPError) as e: post("/v1/list_missions",{},"a"*32,"https://evil.example")
            self.assertEqual(e.exception.code,403)
            with self.assertRaises(urllib.error.HTTPError) as e: post("/v1/decide_task",{},"b"*32)
            self.assertEqual(e.exception.code,403)
            with post("/mcp",{"jsonrpc":"2.0","id":1,"method":"tools/list"},"b"*32) as r: self.assertIn("claim_task",[x["name"] for x in json.load(r)["result"]["tools"]])
        finally: s.shutdown();s.server_close();thread.join()

if __name__=="__main__": unittest.main()
