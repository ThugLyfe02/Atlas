"""Optional workspace-wide research budget; uncertain reservations retain their full charge."""
from .core import Conflict,Forbidden

class ResearchAdmission:
    def __init__(self,k):self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS research_admission_policy(slot INTEGER PRIMARY KEY CHECK(slot=1),cap INTEGER NOT NULL,parallel INTEGER NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS research_admission(id TEXT PRIMARY KEY,budget INTEGER NOT NULL,state TEXT NOT NULL,actual INTEGER)")
    def configure(self,cap,parallel,actor):
        if actor!="operator":raise Forbidden("operator only")
        if type(cap) is not int or not 100<=cap<=10**9 or type(parallel) is not int or not 1<=parallel<=32:raise ValueError("research budget bounds")
        with self.k.tx() as db:
            self.install(db)
            old=db.execute("SELECT cap,parallel FROM research_admission_policy WHERE slot=1").fetchone()
            if old and tuple(old)!=(cap,parallel):raise Conflict("research policy immutable")
            db.execute("INSERT OR IGNORE INTO research_admission_policy VALUES (1,?,?)",(cap,parallel))
            return self.snapshot(db)
    def snapshot(self,db):
        self.install(db)
        p=db.execute("SELECT cap,parallel FROM research_admission_policy WHERE slot=1").fetchone()
        active,charged=db.execute("SELECT coalesce(sum(state='held'),0),coalesce(sum(CASE WHEN state='settled' THEN actual ELSE budget END),0) FROM research_admission").fetchone()
        return {"configured":bool(p),"cap":p[0] if p else None,"parallel":p[1] if p else None,"active":active,"charged":charged,"units":"local evaluation calls"}
    def reserve(self,db,key,budget):
        s=self.snapshot(db)
        if not s["configured"]:return False
        if s["active"]>=s["parallel"] or s["charged"]+budget>s["cap"]:raise Conflict("research admission exhausted")
        db.execute("INSERT INTO research_admission VALUES (?,?,'held',NULL)",(key,budget))
        return True
    def settle(self,db,key,actual):
        self.install(db)
        row=db.execute("SELECT budget,state FROM research_admission WHERE id=?",(key,)).fetchone()
        if not row:return
        if row["state"]!="held" or type(actual) is not int or not 0<=actual<=row["budget"]:raise Conflict("invalid research settlement")
        db.execute("UPDATE research_admission SET state='settled',actual=? WHERE id=?",(actual,key))
    def fail(self,db,key):
        self.install(db)
        db.execute("UPDATE research_admission SET state='failed' WHERE id=? AND state='held'",(key,))
    def status(self,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:return self.snapshot(db)
