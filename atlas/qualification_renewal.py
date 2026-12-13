"""Append-only renewal of a released asset's signed assurance.

Renewal changes qualification evidence, never program identity or lineage.
Security prepares a proposed receipt set; release separately approves it.
Revocation of the asset itself is permanent.
"""
import json
from .core import canonical,digest,Conflict,Forbidden,Missing
from .governance import Governance
from .sealed_evaluation import SealedEvaluation
from .treasury import Treasury

class QualificationRenewal:
    def __init__(self,k):self.k=k
    def install(self,db):
        Treasury(self.k).install(db)
        db.execute("CREATE TABLE IF NOT EXISTS qualification_renewal(id TEXT PRIMARY KEY,asset TEXT NOT NULL,body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS qualification_renewal_current(asset TEXT PRIMARY KEY,generation INTEGER NOT NULL,receipt TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS qualification_renewal_approval(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
    def current(self,db,asset,original):
        self.install(db)
        row=db.execute("SELECT generation,receipt FROM qualification_renewal_current WHERE asset=?",(asset,)).fetchone()
        if not row:return 0,original
        approval=db.execute("SELECT body FROM qualification_renewal_approval WHERE id=?",(row["receipt"],)).fetchone()
        if not approval:raise Conflict("renewal approval missing")
        a=json.loads(approval[0])
        if digest(a)!=row["receipt"] or a["asset"]!=asset or a["generation"]!=row["generation"]:raise Conflict("renewal projection integrity")
        proposal=self.load(db,a["proposal"])
        if proposal["asset"]!=asset or proposal["generation"]+1!=a["generation"]:raise Conflict("renewal binding")
        return row["generation"],proposal["receipts"]
    def load(self,db,key):
        row=db.execute("SELECT body,asset FROM qualification_renewal WHERE id=?",(key,)).fetchone()
        if not row:raise Missing("renewal absent")
        b=json.loads(row["body"])
        if digest(b)!=key or b["asset"]!=row["asset"]:raise Conflict("renewal integrity")
        return b
    def base(self,db,asset):
        t=Treasury(self.k)
        b=t.load(db,"treasury_release",asset)
        if db.execute("SELECT 1 FROM treasury_revoked WHERE id=?",(asset,)).fetchone():raise Conflict("asset revoked")
        r=t.load(db,"treasury_reproduction",b["reproduction"]);n=t.load(db,"treasury_nomination",r["nomination"])
        from .cortex import Cortex
        c=Cortex(self.k);c.install(db)
        if not all(c.check(db,e,self.k.clock())["usable"] for e in b["evidence"]):raise Conflict("asset evidence unavailable")
        if b["program"]!=n["candidate"] or not r["report"]["superiority_signal"] or b.get("parents",[])!=n.get("parents",[]):raise Conflict("qualification mismatch")
        for parent in b.get("parents",[]):t._usable(db,parent)
        if n.get("conserve"):
            from .conservation import check
            sources=n.get("parents",[])+([n["repaired_from"]] if n.get("repaired_from") else [])
            if check(db,self.k,b["program"],sources)!=r.get("conservation"):raise Conflict("conservation stale")
        return b,r,n
    def propose(self,token,asset,receipts,expected_generation):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="security":raise Forbidden("security reviewer required")
        if type(expected_generation) is not int or expected_generation<0:raise ValueError("generation")
        if not isinstance(receipts,list) or not receipts:raise ValueError("receipts required")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db);b,r,n=self.base(db,asset)
            original=b.get("sealed_receipts",[b["sealed_receipt"]] if b.get("sealed_receipt") else [])
            generation,old=self.current(db,asset,original)
            if generation!=expected_generation:raise Conflict("stale generation")
            SealedEvaluation(self.k).require_quorum(db,r["nomination"],receipts,b["release_principal"])
            if sorted(receipts)==sorted(old):raise Conflict("no qualification change")
            body={"asset":asset,"generation":generation,"previous":sorted(old),"receipts":sorted(receipts),"security":p}
            key=digest(body)
            db.execute("INSERT OR IGNORE INTO qualification_renewal VALUES (?,?,?)",(key,asset,canonical(body)))
            return {"id":key,**body}
    def approve(self,token,proposal):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="release":raise Forbidden("release authority required")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db);q=self.load(db,proposal);b,r,n=self.base(db,q["asset"])
            if p in (q["security"],n["proposer"],r["evaluator"],n.get("source_evaluator")):raise Forbidden("separate release required")
            original=b.get("sealed_receipts",[b["sealed_receipt"]] if b.get("sealed_receipt") else [])
            generation,old=self.current(db,q["asset"],original)
            if generation!=q["generation"] or sorted(old)!=q["previous"]:raise Conflict("renewal superseded")
            SealedEvaluation(self.k).require_quorum(db,r["nomination"],q["receipts"],p)
            body={"asset":q["asset"],"generation":generation+1,"proposal":proposal,"release":p}
            key=digest(body)
            db.execute("INSERT INTO qualification_renewal_approval VALUES (?,?)",(key,canonical(body)))
            db.execute("INSERT INTO qualification_renewal_current VALUES (?,?,?) ON CONFLICT(asset) DO UPDATE SET generation=excluded.generation,receipt=excluded.receipt",(q["asset"],generation+1,key))
            self.k.event(db,p,"qualification.renewed",{"asset":q["asset"],"receipt":key,"generation":generation+1})
            return {"id":key,**body}
