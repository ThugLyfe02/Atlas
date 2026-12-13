"""Convert mutation-survivor diagnostics into independently reviewed regression constraints.

Synthetic probes use the reference as a behavioral oracle, not independent truth.
Only explicitly approved probes enter historical conservation; never holdout scoring.
"""
import json
from .core import canonical,digest,Conflict,Forbidden,Missing
from .treasury import Treasury
from .mutation_lab import MutationLab
from .conservation import constraints
from .experiments import transform
from .governance import Governance

# Fixed synthetic domain; no external actions or arbitrary code.
PROBES=(""," ","a","A","  A  ","a  b","b a","B a","A\tB","\nA\n","ß","SS","İ","é","e\u0301","a A","0  A","a\n b","\t","A b A","a  A  b","Z a 1")

class RegressionFoundry:
    def __init__(self,k):self.k=k
    def install(self,db):
        MutationLab(self.k).install(db)
        db.execute("CREATE TABLE IF NOT EXISTS regression_proposal(id TEXT PRIMARY KEY,asset TEXT NOT NULL REFERENCES treasury_release(id),body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS regression_approved(id TEXT PRIMARY KEY REFERENCES regression_proposal(id),body TEXT NOT NULL,hash TEXT NOT NULL)")
    def propose(self,token,audit):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="evaluator":raise Forbidden("evaluator only")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db)
            row=db.execute("SELECT body FROM mutation_audit WHERE id=?",(audit,)).fetchone()
            if not row:raise Missing("audit absent")
            a=json.loads(row[0])
            if digest(a)!=audit:raise Conflict("audit integrity")
            b,r,n=Treasury(self.k)._usable(db,a["asset"])
            if digest(sorted(constraints(db,self.k,[a["asset"]])))!=a["corpus"]:raise Conflict("audit stale")
            survivors=[x["program"] for x in a["mutants"] if not x["detected"]]
            candidates=[]
            for value in PROBES:
                expected=transform(value,b["program"])
                distinguished=[digest(q) for q in survivors if transform(value,q)!=expected]
                if distinguished:candidates.append((value,expected,sorted(distinguished)))
            # Deterministic greedy set cover, capped; reference output is only a proposed oracle.
            uncovered={digest(q) for q in survivors};chosen=[]
            while uncovered and candidates and len(chosen)<16:
                best=min(candidates,key=lambda x:(-len(uncovered.intersection(x[2])),len(x[0]),x[0]))
                covered=uncovered.intersection(best[2])
                if not covered:break
                candidates.remove(best);uncovered-=covered
                chosen.append({"input":best[0],"expected":best[1],"distinguishes":sorted(covered)})
            body={"asset":a["asset"],"audit":audit,"proposer":p,"probes":chosen,"undistinguished":sorted(uncovered),"scope":"synthetic reference-derived regression proposal","qualification_authorized":False}
            key=digest(body)
            if db.execute("INSERT OR IGNORE INTO regression_proposal VALUES (?,?,?)",(key,a["asset"],canonical(body))).rowcount:
                self.k.event(db,p,"regression.proposed",{"id":key,"probes":len(chosen)})
            return {"id":key,**body}
    def approve(self,token,proposal,indices,evidence):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="release":raise Forbidden("release only")
        if not isinstance(indices,list) or not indices or len(indices)>16 or any(type(i) is not int or i<0 for i in indices) or len(set(indices))!=len(indices):raise ValueError("probe indices")
        if not isinstance(evidence,list) or not 1<=len(evidence)<=32 or any(not isinstance(x,str) for x in evidence):raise ValueError("evidence required")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db)
            row=db.execute("SELECT body FROM regression_proposal WHERE id=?",(proposal,)).fetchone()
            if not row:raise Missing("proposal absent")
            b=json.loads(row[0])
            if digest(b)!=proposal:raise Conflict("proposal integrity")
            if p==b["proposer"]:raise Forbidden("separate review required")
            source,_,_=Treasury(self.k)._usable(db,b["asset"])
            if max(indices)>=len(b["probes"]):raise ValueError("probe index")
            from .cortex import Cortex
            c=Cortex(self.k);c.install(db)
            if not all(c.check(db,x,self.k.clock())["usable"] for x in evidence):raise Conflict("evidence unavailable")
            selected=[b["probes"][i] for i in sorted(indices)]
            if not all(transform(x["input"],source["program"])==x["expected"] for x in selected):raise Conflict("reference changed")
            body={"proposal":proposal,"asset":b["asset"],"reviewer":p,"indices":sorted(indices),"evidence":sorted(set(evidence)),"scope":"reviewed historical behavioral constraints only"}
            h=digest(body)
            old=db.execute("SELECT hash FROM regression_approved WHERE id=?",(proposal,)).fetchone()
            if old and old[0]!=h:raise Conflict("approval immutable")
            if not old:
                db.execute("INSERT INTO regression_approved VALUES (?,?,?)",(proposal,canonical(body),h))
                self.k.event(db,p,"regression.approved",{"id":proposal,"count":len(indices)})
            return {"id":proposal,"approved":len(indices),"qualification_authorized":False}

def approved_constraints(db,k,asset):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='regression_approved'").fetchone():return {}
    from .cortex import Cortex
    c=Cortex(k);c.install(db);out={}
    for row in db.execute("SELECT a.id,a.body,a.hash,p.body AS proposal FROM regression_approved a JOIN regression_proposal p ON p.id=a.id WHERE p.asset=?",(asset,)):
        approval=json.loads(row["body"]);proposal=json.loads(row["proposal"])
        if digest(approval)!=row["hash"] or digest(proposal)!=row["id"] or approval["proposal"]!=row["id"] or approval["asset"]!=asset or proposal["asset"]!=asset:raise Conflict("regression approval integrity")
        # Stale evidence cannot silently remove a constraint and make qualification appear valid.
        if not all(c.check(db,e,k.clock())["usable"] for e in approval["evidence"]):raise Conflict("regression approval evidence unavailable")
        for i in approval["indices"]:
            probe=proposal["probes"][i];key=digest([probe["input"],probe["expected"]])
            out[key]={"input":probe["input"],"expected":probe["expected"]}
    return out
