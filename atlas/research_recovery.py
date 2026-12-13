"""Security-reviewed interruption retirement. Never refunds uncertain compute or recycles holdouts."""
import json
from .core import canonical,digest,Conflict,Forbidden,Missing
from .governance import Governance
from .cortex import Cortex
from .research_admission import ResearchAdmission
from .research_outbox import ResearchOutbox

class ResearchRecovery:
    def __init__(self,k):self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS research_retirement(suite TEXT PRIMARY KEY,body TEXT NOT NULL,hash TEXT NOT NULL)")
    def retire(self,token,suite,reservation,evidence):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="security":raise Forbidden("security review required")
        if not isinstance(evidence,list) or not 1<=len(evidence)<=32 or any(not isinstance(x,str) for x in evidence):raise ValueError("evidence required")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db)
            old=db.execute("SELECT body,hash FROM research_retirement WHERE suite=?",(suite,)).fetchone()
            if old:
                body=json.loads(old["body"])
                if digest(body)!=old["hash"] or body["reservation"]!=reservation or body["reviewer"]!=p or body["evidence"]!=sorted(set(evidence)):raise Conflict("retirement mismatch")
                return {"id":old["hash"],**body,"replayed":True}
            row=db.execute("SELECT report FROM experiment_holdout WHERE suite=?",(suite,)).fetchone()
            if not row:raise Missing("holdout absent")
            receipt=json.loads(row[0])
            if receipt.get("scope")!="GEPA reserved holdout" or receipt.get("reservation")!=reservation:raise Conflict("reservation not current")
            c=Cortex(self.k);c.install(db)
            if not all(c.check(db,x,self.k.clock())["usable"] for x in evidence):raise Conflict("termination evidence unavailable")
            # The reviewer attests that the old worker has stopped. We cannot prove process death here.
            body={"suite":suite,"reservation":reservation,"reviewer":p,"evidence":sorted(set(evidence)),"charge":"full reserved budget retained","termination":"security reviewer attested","authority":"none"}
            h=digest(body)
            ResearchAdmission(self.k).fail(db,reservation)
            db.execute("UPDATE experiment_holdout SET report=? WHERE suite=?",(canonical({**receipt,"scope":"GEPA failed; holdout retired","retirement":h}),suite))
            db.execute("INSERT INTO research_retirement VALUES (?,?,?)",(suite,canonical(body),h))
            ResearchOutbox(self.k).emit(db,"gepa.failed",suite)
            self.k.event(db,p,"research.retired",{"suite":suite,"receipt":h})
            return {"id":h,**body,"replayed":False}
