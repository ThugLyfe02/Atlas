"""Isolated end-to-end cross-subsystem revocation qualification."""
import tempfile
import json
from atlas.core import Kernel,Conflict
from atlas.factory import Factory
from atlas.campaign import Campaign
from atlas.governance import Governance
from atlas.cortex import Cortex
from atlas.treasury import Treasury
from atlas.asset_manifest import manifest,verify
from atlas.cognitive_cache import CognitiveCache
from atlas.dependency_intelligence import impact
from atlas.compounding import Compounding

def run():
    with tempfile.TemporaryDirectory(prefix="atlas-knowledge-") as d:
        k=Kernel(d+"/db");g=Governance(k);t=Treasury(k);f=Factory(k);c=Cortex(k)
        p=g.issue("p","proposer",600,"operator");e=g.issue("e","evaluator",600,"operator");r=g.issue("r","release",600,"operator")
        root=c.add("root","fixture",[],600,"operator")["id"]
        child=c.add("child","fixture",[root],600,"operator")["id"]
        def suite(offset):
            return f.freeze([dict(id="c"+str(i),input="  ITEM "+str(offset+i)+"  ",expected="item "+str(offset+i),critical=i==19,split="train" if i<5 else "validation" if i<10 else "holdout") for i in range(20)],"operator")
        campaign=Campaign(k).run(suite(0),["identity"],50,"operator")["id"]
        n=t.nominate(p,campaign);rep=t.reproduce(e,n,suite(100));a=t.release(r,rep["id"],[child])
        comp=Compounding(k);rows=[dict(id="c"+str(i),baseline=False,candidate=True,baseline_cost=2,candidate_cost=1,critical=False) for i in range(10)]
        study=comp.study("base","candidate","fixture",rows,"operator")["id"]
        b=comp.asset("asset",study,[child],[],"operator")
        pinned=manifest(k,a,"operator")["id"];cache=CognitiveCache(k)
        cache.execute(a,[" ITEM 1 "],"operator")
        cached=cache.execute(a,[" ITEM 1 "],"operator")["hits"]==1
        affected=impact(k,root,"operator")["counts"]
        c.revoke(root,"controlled fixture","operator")
        def blocked(fn):
            try:fn()
            except Conflict:return True
            return False
        checks={"cache_warmed":cached,"dependency_radius":affected=={"evidence":1,"treasury":1,"compound":1},"treasury_blocked":blocked(lambda:t.recall(a,"operator")),"compound_blocked":blocked(lambda:comp.recall(b,"operator")),"manifest_blocked":blocked(lambda:verify(k,a,pinned,"operator")),"cached_execution_blocked":blocked(lambda:cache.execute(a,[" ITEM 1 "],"operator")),"journal_valid":k.audit()["valid"]}
        return {"checks":checks,"passed":all(checks.values()),"scope":"isolated synthetic local revocation campaign"}
if __name__=="__main__":
    result=run();print(json.dumps(result,sort_keys=True));raise SystemExit(0 if result["passed"] else 1)
