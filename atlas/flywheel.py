"""Durable, explicitly authorized research selection and requalification lifecycle.

A selection is research metadata only. No external dispatch or production authority.
"""
import json
from .core import canonical,digest,identifier,Conflict,Forbidden,Missing
from .governance import Governance
from .promotion_gate import PromotionGate
from .cortex import Cortex
from .research_outbox import ResearchOutbox

class Flywheel:
    def __init__(self,k):self.k=k
    def install(self,db):
        PromotionGate(self.k).install(db)
        db.execute("CREATE TABLE IF NOT EXISTS flywheel_selection(slot TEXT PRIMARY KEY,generation INTEGER NOT NULL,receipt TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS flywheel_receipt(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS flywheel_incident(receipt TEXT PRIMARY KEY REFERENCES flywheel_receipt(id),body TEXT NOT NULL)")
    def validate(self,db,result,release=None):
        gate=PromotionGate(self.k);r,b=gate.load(db,result);gate.current(db,r,b)
        row=db.execute("SELECT body,hash FROM shadow_review WHERE result=?",(result,)).fetchone()
        if not row:raise Conflict("security review required")
        review=json.loads(row["body"])
        if digest(review)!=row["hash"] or review["result"]!=result or not review["accepted"]:raise Conflict("accepted review required")
        if len({b["proposer"],r["evaluator"],review["reviewer"]})!=3:raise Conflict("review separation")
        if release in (b["proposer"],r["evaluator"],review["reviewer"]):raise Forbidden("independent release required")
        c=Cortex(self.k);c.install(db)
        if not all(c.check(db,x,self.k.clock())["usable"] for x in review["evidence"]):raise Conflict("review evidence unavailable")
        return b,row["hash"]
    def select(self,token,slot,result,expected_generation):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="release":raise Forbidden("release only")
        identifier(slot)
        if type(expected_generation) is not int or expected_generation<0:raise ValueError("generation")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db)
            b,h=self.validate(db,result,p)
            old=db.execute("SELECT generation,receipt FROM flywheel_selection WHERE slot=?",(slot,)).fetchone()
            gen=old["generation"] if old else 0
            if gen!=expected_generation:raise Conflict("stale generation")
            if old:
                prev=self.load(db,old["receipt"])
                if prev["candidate"]!=b["baseline"]:raise Conflict("challenger baseline must equal current selection")
            body=dict(slot=slot,generation=gen+1,result=result,review=h,baseline=b["baseline"],candidate=b["candidate"],release=p,authority="none")
            key=digest(body)
            db.execute("INSERT INTO flywheel_receipt VALUES (?,?)",(key,canonical(body)))
            db.execute("INSERT INTO flywheel_selection VALUES (?,?,?) ON CONFLICT(slot) DO UPDATE SET generation=excluded.generation,receipt=excluded.receipt",(slot,gen+1,key))
            ResearchOutbox(self.k).emit(db,"flywheel.selected",key)
            self.k.event(db,p,"flywheel.selected",{"id":key,"slot":slot,"generation":gen+1})
            return {"id":key,**body,"deployment_authorized":False}
    def load(self,db,key):
        row=db.execute("SELECT body FROM flywheel_receipt WHERE id=?",(key,)).fetchone()
        if not row:raise Missing("selection absent")
        b=json.loads(row[0])
        if digest(b)!=key:raise Conflict("selection integrity")
        return b
    def current(self,db,key):
        b=self.load(db,key)
        plan,h=self.validate(db,b["result"],b["release"])
        if h!=b["review"] or plan["candidate"]!=b["candidate"] or plan["baseline"]!=b["baseline"]:raise Conflict("selection binding mismatch")
        return b
    def sweep(self,actor,limit=100,after=""):
        if actor!="operator":raise Forbidden("operator only")
        if type(limit) is not int or not 1<=limit<=1000 or not isinstance(after,str):raise ValueError("pagination")
        with self.k.tx() as db:
            self.install(db);rows=db.execute("SELECT * FROM flywheel_selection WHERE slot>? ORDER BY slot LIMIT ?",(after,limit)).fetchall()
            results=[]
            for row in rows:
                key=row["receipt"];b=self.load(db,key)
                if b["slot"]!=row["slot"] or b["generation"]!=row["generation"]:raise Conflict("projection mismatch")
                try:self.current(db,key);usable=True
                except (Conflict,Missing,Forbidden):usable=False
                if not usable:
                    incident=dict(receipt=key,slot=b["slot"],candidate=b["candidate"],reason="current qualification failed")
                    if db.execute("INSERT OR IGNORE INTO flywheel_incident VALUES (?,?)",(key,canonical(incident))).rowcount:
                        ResearchOutbox(self.k).emit(db,"flywheel.requalification_required",key)
                        self.k.event(db,actor,"flywheel.requalification_required",{"id":key,"slot":b["slot"]})
                results.append({"slot":b["slot"],"receipt":key,"generation":b["generation"],"usable":usable})
            return {"selections":results,"next_after":rows[-1]["slot"] if len(rows)==limit else None,"deployment_authorized":False}
