"""Synthetic protocol qualification, not a live upstream application test."""
import json
import tempfile
import threading
import unittest
from atlas.core import Kernel
from atlas.interface import serve
from atlas.local_worker import post

class CrossBackendHTTP(unittest.TestCase):
    def test_verified_handoff(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db")
            tokens={"operator":"a"*32,"rakazo":"b"*32,"infinitary":"c"*32}
            server=serve(k,tokens,"127.0.0.1",0)
            thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
            url="http://127.0.0.1:"+str(server.server_port)
            def call(token,name,args):
                return post(url+"/v1/"+name,args,token)
            def mcp(token,name,args):
                response=post(url+"/mcp",{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":name,"arguments":args}},token)
                self.assertFalse(response["result"].get("isError",False))
                return json.loads(response["result"]["content"][0]["text"])
            try:
                plan={"goal":"fixture handoff","attempt_budget":3,"tasks":[
                    dict(id="research",title="Research",instruction="fixture",kind="research",effect="read",verify=True),
                    dict(id="review",title="Engineering review",instruction="fixture",kind="review",effect="read",verify=True,depends_on=["research"])]}
                mid=call(tokens["operator"],"submit_mission",{"spec":plan,"idempotency_key":"cross"})["id"]
                def issue(p,b):
                    return call(tokens["operator"],"identity_issue",dict(principal=p,backend=b,mission=mid,ttl=600))["token"]
                r,i=issue("researcher","rakazo"),issue("engineer","infinitary")
                self.assertIsNone(mcp(i,"claim_task",{}))
                def finish(token,job):
                    return mcp(token,"complete_task",dict(mission=mid,task=job["task"]["id"],lease=job["lease"],success=True,summary="fixture answer",evidence=[dict(source="fixture",observation="synthetic evidence")]))
                def verify(task):
                    data=call(tokens["operator"],"list_missions",{})
                    row=next(t for t in data[0]["tasks"] if t["id"]==task)
                    return call(tokens["operator"],"verify_result",dict(mission=mid,task=task,result_hash=row["result_hash"],accept=True,source="fixture-review",observation="synthetic independent assertion"))
                self.assertEqual(finish(r,mcp(r,"claim_task",{}))["status"],"verification")
                self.assertIsNone(mcp(i,"claim_task",{}))
                verify("research")
                j=mcp(i,"claim_task",{})
                self.assertEqual(j["dependencies"][0]["task"],"research")
                self.assertEqual(finish(i,j)["status"],"verification")
                verify("review")
                self.assertEqual([t["status"] for t in k.missions()[0]["tasks"]],["done","done"])
                self.assertTrue(k.audit()["valid"])
            finally:
                server.shutdown(); server.server_close(); thread.join()
