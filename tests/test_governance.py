import tempfile
import unittest
from atlas.core import Kernel,Forbidden,Conflict
from atlas.governance import Governance
class GovernanceTests(unittest.TestCase):
    def test_roles_and_revocation(self):
        with tempfile.TemporaryDirectory() as d:
            g=Governance(Kernel(d+"/db"))
            p,e,s,r=[g.issue(x,x,600,"operator") for x in ("proposer","evaluator","security","release")]
            c=g.dispatch(p,"propose",dict(artifact_hash="a"*64,suite_hash="b"*64,slot="test"))["candidate"]
            args=dict(candidate=c,accepted=True,receipt="fixture")
            with self.assertRaises(Forbidden): g.dispatch(p,"review",args)
            g.dispatch(e,"review",args)
            with self.assertRaises(Conflict): g.dispatch(r,"select",dict(candidate=c,expected_generation=0))
            g.dispatch(s,"review",args)
            self.assertFalse(g.dispatch(r,"select",dict(candidate=c,expected_generation=0))["deployed"])
            g.revoke("release","operator")
            with self.assertRaises(Forbidden): g.dispatch(r,"select",dict(candidate=c,expected_generation=1))
    def test_no_worker_provision(self):
        with tempfile.TemporaryDirectory() as d:
            g=Governance(Kernel(d+"/db"))
            with self.assertRaises(Forbidden): g.issue("x","release",600,"rakazo")

    def test_revocation_between_auth_and_write(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            g=Governance(Kernel(d+"/db"))
            p=g.issue("proposer","proposer",600,"operator")
            auth=g.authenticate
            def raced(token):
                result=auth(token)
                g.revoke("proposer","operator")
                return result
            with patch.object(g,"authenticate",side_effect=raced):
                with self.assertRaises(Forbidden):
                    g.dispatch(p,"propose",dict(artifact_hash="a"*64,suite_hash="b"*64,slot="test"))
