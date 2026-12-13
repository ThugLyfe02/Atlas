import unittest, tempfile, threading, json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from atlas.core import Kernel,Conflict,Forbidden
from atlas.interface import dispatch,serve
from atlas.local_worker import run_once,post

def plan(local=False):
    return {'goal':'Test gate','tasks':[{'id':'a','title':'Research','instruction':'Analyze inputs','kind':'research','effect':'read','verify':True,'local_inference':local},{'id':'b','title':'Review','instruction':'Review','kind':'review','effect':'read','depends_on':['a']}]}

class V02(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.k=Kernel(self.tmp.name+'/db')
    def tearDown(self):self.tmp.cleanup()
    def pending(self):
        m=self.k.submit(plan(),'key','operator')['id'];j=self.k.claim('rakazo','rakazo');self.k.finish(m,'a',j['lease'],'rakazo',True,[{'source':'test','observation':'test'}],'answer');return m,self.k.missions()[0]['tasks'][0]['result_hash']
    def test_gate_and_stale_hash(self):
        m,h=self.pending();self.assertIsNone(self.k.claim('infinitary','infinitary'));self.assertRaises(Conflict,self.k.verify_result,m,'a','bad',True,'s','o','operator');self.assertRaises(Forbidden,self.k.verify_result,m,'a',h,True,'s','o','rakazo');self.k.verify_result(m,'a',h,True,'s','o','operator');self.assertEqual(self.k.claim('infinitary','infinitary')['task']['id'],'b');self.assertTrue(self.k.audit()['valid'])
    def test_rejected_result_blocks(self):
        m,h=self.pending();self.k.verify_result(m,'a',h,False,'s','o','operator');self.assertEqual([t['status'] for t in self.k.missions()[0]['tasks']],['failed','blocked'])
    def test_replay_review(self):
        m,h=self.pending();self.k.verify_result(m,'a',h,True,'s','o','operator');self.assertRaises(Conflict,self.k.verify_result,m,'a',h,True,'s','o','operator')
    def test_worker_scope(self):
        for name in ['submit_mission','list_missions','recall_memory','verify_result']:
            self.assertRaises(Forbidden,dispatch,self.k,'rakazo',name,{})
    def test_inference_admission(self):
        p=plan(True);p['tasks'][0]['verify']=False;self.assertRaises(ValueError,self.k.submit,p,'bad','operator');self.k.submit(plan(True),'good','operator');self.assertIsNone(self.k.claim('rakazo','rakazo'));self.assertIsNotNone(self.k.claim('rakazo','rakazo',local_inference=True))
    def test_nonloopback_denied(self):
        self.assertRaises(ValueError,post,'https://example.com',{});self.assertRaises(ValueError,post,'http://127.0.0.1:80@evil.example',{})
    def test_http_worker(self):
        self.k.submit(plan(True),'local','operator'); seen=[]
        class Model(BaseHTTPRequestHandler):
            def do_POST(self):
                seen.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))));body=json.dumps({'choices':[{'message':{'content':'fixture response'}}]}).encode();self.send_response(200);self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
            def log_message(self,*a):pass
        servers=[serve(self.k,{'operator':'a'*32,'rakazo':'b'*32,'infinitary':'c'*32},'127.0.0.1',0),ThreadingHTTPServer(('127.0.0.1',0),Model)]; threads=[]
        try:
            for s in servers:
                t=threading.Thread(target=s.serve_forever,daemon=True);t.start();threads.append(t)
            r=run_once('http://127.0.0.1:'+str(servers[0].server_port),'http://127.0.0.1:'+str(servers[1].server_port)+'/v1','fixture','b'*32);self.assertEqual(r['status'],'verification');self.assertEqual(len(seen),1);self.assertNotIn('tools',seen[0]);self.assertIsNone(self.k.claim('infinitary','infinitary'))
        finally:
            for s in servers:s.shutdown();s.server_close()
            for t in threads:t.join()
