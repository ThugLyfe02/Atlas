"""Independent security review of shadow research receipts; no production authority."""
import json
from .core import canonical,digest,Forbidden,Conflict,Missing
from .governance import Governance
from .shadow_campaign import ShadowCampaign
from .treasury import Treasury
from .conservation import check
from .cortex import Cortex

class PromotionGate:
    def __init__(self,k):self.k=k
    def install(self,db):
        ShadowCampaign(self.k).install(db)
        db.execute("CREATE TABLE IF NOT EXISTS shadow_review(result TEXT PRIMARY KEY REFERENCES shadow_result(id),body TEXT NOT NULL,hash TEXT NOT NULL)")
    def review(self,token,result,accepted,evidence):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="security":raise Forbidden("security reviewer required")
        if type(accepted) is not bool or not isinstance(evidence,list) or not 1<=len(evidence)<=32 or any(not isinstance(x,str) for x in evidence):raise ValueError("review arguments")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db)
            r,b=self.load(db,result)
            if p in (r["evaluator"],b["proposer"]):raise Forbidden("separate reviewer required")
            c=Cortex(self.k);c.install(db)
            if not all(c.check(db,x,self.k.clock())["usable"] for x in evidence):raise Conflict("review evidence unavailable")
            if accepted:self.current(db,r,b)
            body=dict(result=result,reviewer=p,accepted=accepted,evidence=sorted(set(evidence)),authority="none")
            h=digest(body);old=db.execute("SELECT hash FROM shadow_review WHERE result=?",(result,)).fetchone()
            if old and old[0]!=h:raise Conflict("review immutable")
            if not old:
                db.execute("INSERT INTO shadow_review VALUES (?,?,?)",(result,canonical(body),h))
                self.k.event(db,p,"shadow.reviewed",{"id":result,"accepted":accepted})
            return {"id":h,**body}
    def load(self,db,result):
        row=db.execute("SELECT body,plan FROM shadow_result WHERE id=?",(result,)).fetchone()
        if not row:raise Missing("shadow result absent")
        r=json.loads(row["body"])
        if digest(r)!=result or r["plan"]!=row["plan"]:raise Conflict("result integrity")
        row=db.execute("SELECT body FROM shadow_plan WHERE id=?",(r["plan"],)).fetchone()
        if not row:raise Missing("plan absent")
        b=json.loads(row["body"])
        if digest(b)!=r["plan"]:raise Conflict("plan integrity")
        return r,b
    def current(self,db,r,b):
        if not r["research_eligible"]:raise Conflict("shadow result ineligible")
        t=Treasury(self.k);t._usable(db,b["baseline"]);candidate,_,_=t._usable(db,b["candidate"])
        current=check(db,self.k,candidate["program"],[b["baseline"],b["candidate"]])
        if not current["passed"] or current!=r["conservation"]:raise Conflict("conservation changed")
    def inspect(self,result,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db);r,b=self.load(db,result)
            row=db.execute("SELECT body,hash FROM shadow_review WHERE result=?",(result,)).fetchone()
            eligible=False
            if row:
                review=json.loads(row["body"])
                if digest(review)!=row["hash"] or review["result"]!=result:raise Conflict("review integrity")
                c=Cortex(self.k);c.install(db)
                try:
                    self.current(db,r,b)
                    eligible=review["accepted"] and all(c.check(db,x,self.k.clock())["usable"] for x in review["evidence"])
                except (Missing,Conflict):pass
            return {"result":result,"review_present":bool(row),"research_review_eligible":eligible,"production_qualified":False,"deployment_authorized":False}
