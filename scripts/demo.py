"""Synthetic deterministic demonstration only; no model or external calls."""
import json
import tempfile
from atlas.core import Kernel

def demo(k):
    plan={"goal":"DEMO: Compare two source observations, draft an engineering recommendation and request review","tasks":[{"id":"research","title":"Research","instruction":"Use fixture observations only","kind":"research","effect":"read"},{"id":"build","title":"Prepare isolated patch","instruction":"Synthetic fixture; no real write","kind":"engineering","effect":"change","target":"demo fixture worktree","depends_on":["research"]},{"id":"review","title":"Independent review","instruction":"Synthetic fixture only","kind":"review","effect":"read","depends_on":["build"]}]}
    mid=k.submit(plan,"demo-v1","operator")["id"]
    job=k.claim("rakazo","rakazo"); k.finish(mid,"research",job["lease"],"rakazo",True,[{"source":"fixture://research","observation":"Synthetic observation; not external evidence"}],"Simulated research")
    task=next(t for m in k.missions() for t in m["tasks"] if t["id"]=="build")
    k.decide(mid,"build",task["spec_hash"],True,"operator")
    job=k.claim("infinitary","infinitary"); k.finish(mid,"build",job["lease"],"infinitary",True,[{"source":"fixture://patch","observation":"Simulated patch; no code executed"}],"Simulated engineering")
    job=k.claim("infinitary","infinitary"); k.finish(mid,"review",job["lease"],"infinitary",True,[{"source":"fixture://review","observation":"Simulated review; not independent verification"}],"Simulated review")
    return {"missions":k.missions(),"audit":k.audit()}
if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp: print(json.dumps(demo(Kernel(tmp+"/demo.db")),indent=2))
