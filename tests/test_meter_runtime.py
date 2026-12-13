import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from atlas.core import Kernel, Conflict
from atlas.interface import serve, dispatch
from atlas.identity import Identities
from atlas.local_worker import run_once, post

class MeterRuntime(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory(); self.addCleanup(d.cleanup)
        self.k=Kernel(d.name+"/db")
        self.m=self.k.submit({"goal":"budget","tasks":[dict(id=i,title=i,instruction="fixture",kind="research",effect="read",verify=True,local_inference=True) for i in ("a","b")]},"budget","operator")["id"]
        self.i=Identities(self.k)
        self.token=self.i.issue("worker","rakazo",self.m,600,"operator")
    def configure(self):
        return dispatch(self.k,"operator","meter_configure",dict(mission=self.m,cap=100,per_attempt=100))
    def test_no_unmetered_scoped_claim(self):
        self.assertIsNone(self.i.dispatch(self.token,"claim_task",{"local_inference":True}))
    def test_one_shot_and_cap(self):
        self.configure()
        j=self.i.dispatch(self.token,"claim_task",{"local_inference":True})
        a=dict(mission=self.m,task=j["task"]["id"],lease=j["lease"])
        self.assertEqual(self.i.dispatch(self.token,"inference_dispatch",a),{"max_tokens":100})
        with self.assertRaises(Conflict): self.i.dispatch(self.token,"inference_dispatch",a)
        self.assertIsNone(self.i.dispatch(self.token,"claim_task",{"local_inference":True}))
        self.assertEqual(dispatch(self.k,"operator","meter_status",{"mission":self.m})["remaining"],0)
    def test_http_provider_receives_cap(self):
        self.configure(); seen=[]
        class Model(BaseHTTPRequestHandler):
            def log_message(self,*a): pass
            def do_POST(self):
                seen.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                data=b'{"choices":[{"message":{"content":"fixture"}}]}'
                self.send_response(200); self.send_header("Content-Length",str(len(data))); self.end_headers(); self.wfile.write(data)
        servers=[serve(self.k,{"operator":"a"*32,"rakazo":"b"*32,"infinitary":"c"*32},"127.0.0.1",0),ThreadingHTTPServer(("127.0.0.1",0),Model)]
        threads=[]
        try:
            for s in servers:
                t=threading.Thread(target=s.serve_forever,daemon=True); t.start(); threads.append(t)
            control="http://127.0.0.1:"+str(servers[0].server_port)
            model="http://127.0.0.1:"+str(servers[1].server_port)+"/v1"
            self.assertEqual(run_once(control,model,"fixture",self.token)["status"],"verification")
            self.assertEqual(seen[0]["max_tokens"],100)
            self.assertEqual(run_once(control,model,"fixture",self.token)["status"],"idle")
            self.assertEqual(len(seen),1)
        finally:
            for s in servers: s.shutdown(); s.server_close()
            for t in threads:t.join()
