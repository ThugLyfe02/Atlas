import tempfile
import unittest
from atlas.core import Kernel,Conflict,Forbidden
from atlas.institutional_replay import replay
from atlas.disagreement import analyze
class ReplayTests(unittest.TestCase):
    def test_shadow_and_integrity(self):
        with tempfile.TemporaryDirectory() as d:
            now=[1000.]
            k=Kernel(d+"/db",lambda:now[0])
            m=k.submit({"goal":"fixture","attempt_budget":3,"tasks":[{"id":"a","title":"a","instruction":"a","kind":"research","effect":"read"}]},"fixture","operator")["id"]
            k.claim("rakazo","rakazo",10);now[0]+=11;k.missions()
            policy={"read_retry_limit":1,"retry_with_invalid_evidence":False}
            r=replay(k,m,policy,"operator")
            self.assertEqual(r["changed_decisions"],1)
            self.assertEqual(r,replay(k,m,policy,"operator"))
            with self.assertRaises(Forbidden):replay(k,m,policy,"rakazo")
            with k.tx() as db:db.execute("UPDATE task SET attempt=2")
            with self.assertRaises(Conflict):replay(k,m,policy,"operator")
    def test_joint_errors(self):
        ids=["c"+str(i) for i in range(10)]
        a={i:i!="c0" for i in ids}
        r=analyze(ids,{"a":a,"b":a})
        self.assertEqual(r["unanimous_error_cases"],["c0"])
        self.assertEqual(r["pairs"][0]["error_jaccard"],1)
        self.assertGreater(r["pairs"][0]["excess_joint_error"],0)
