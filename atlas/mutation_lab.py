"""Execute bounded mutations against historical critical competency constraints."""
import json
from .core import canonical,digest,Conflict,Forbidden,Missing
from .treasury import Treasury
from .governance import Governance
from .conservation import constraints
from .experiments import OPS,transform

def mutants(program):
    p=tuple(program);out=set()
    for i in range(len(p)):
        out.add(p[:i]+p[i+1:] or ("identity",))
        for op in OPS:out.add(p[:i]+(op,)+p[i+1:])
        if i+1<len(p):out.add(p[:i]+(p[i+1],p[i])+p[i+2:])
    if len(p)<3:
        for i in range(len(p)+1):
            for op in OPS:out.add(p[:i]+(op,)+p[i:])
    out.discard(p)
    return sorted(out)

class MutationLab:
    def __init__(self,k):self.k=k
    def install(self,db):
        Treasury(self.k).install(db)
        db.execute("CREATE TABLE IF NOT EXISTS mutation_audit(id TEXT PRIMARY KEY,asset TEXT NOT NULL REFERENCES treasury_release(id),body TEXT NOT NULL)")
    def audit(self,token,asset):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="evaluator":raise Forbidden("evaluator only")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db)
            t=Treasury(self.k);b,r,n=t._usable(db,asset)
            if p in (n["proposer"],b["release_principal"]):raise Forbidden("independent evaluator required")
            cases=constraints(db,self.k,[asset])
            if not cases:raise Conflict("no historical critical competencies")
            if any(transform(c["input"],b["program"])!=c["expected"] for c in cases.values()):raise Conflict("reference violates historical contract")
            reports=[]
            for candidate in mutants(b["program"]):
                killed=sorted(i for i,c in cases.items() if transform(c["input"],candidate)!=c["expected"])
                reports.append({"program":list(candidate),"detected":bool(killed),"counterexamples":killed})
            detected=sum(x["detected"] for x in reports)
            body={"asset":asset,"evaluator":p,"corpus":digest(sorted(cases)),"cases":len(cases),"mutants":reports,"detected":detected,"survived":len(reports)-detected,"mutation_score":detected/len(reports) if reports else None,"scope":"historical regression sensitivity; survivors may be equivalent","deployment_authorized":False}
            key=digest(body)
            if db.execute("INSERT OR IGNORE INTO mutation_audit VALUES (?,?,?)",(key,asset,canonical(body))).rowcount:
                self.k.event(db,p,"mutation.audited",{"id":key,"asset":asset,"detected":detected})
            return {"id":key,**body}
    def inspect(self,audit,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db);row=db.execute("SELECT body FROM mutation_audit WHERE id=?",(audit,)).fetchone()
            if not row:raise Missing("audit absent")
            b=json.loads(row[0])
            if digest(b)!=audit:raise Conflict("audit integrity")
            try:
                Treasury(self.k)._usable(db,b["asset"])
                current=digest(sorted(constraints(db,self.k,[b["asset"]])))
                usable=current==b["corpus"]
            except (Conflict,Missing):usable=False
            return {"id":audit,**b,"current":usable}
