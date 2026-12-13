"""Opt-in shared attempt admission across concurrent kernel workers."""
from .core import Conflict,Forbidden
class WorkspaceBudget:
    def __init__(self,k):self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS workspace_budget(slot INTEGER PRIMARY KEY CHECK(slot=1),cap INTEGER NOT NULL,parallel INTEGER NOT NULL,used INTEGER NOT NULL DEFAULT 0)")
    def configure(self,cap,parallel,actor):
        if actor!="operator":raise Forbidden("operator only")
        if type(cap) is not int or not 1<=cap<=10**9 or type(parallel) is not int or not 1<=parallel<=1000:raise ValueError("budget bounds")
        with self.k.tx() as db:
            self.install(db)
            old=db.execute("SELECT cap,parallel FROM workspace_budget WHERE slot=1").fetchone()
            if old:
                if tuple(old)!=(cap,parallel):raise Conflict("workspace budget immutable")
            else:
                if db.execute("SELECT 1 FROM task WHERE status='running'").fetchone():raise Conflict("drain active work before configuration")
                db.execute("INSERT INTO workspace_budget VALUES (1,?,?,0)",(cap,parallel))
                self.k.event(db,actor,"workspace_budget.configured",{"cap":cap,"parallel":parallel})
            return self.snapshot(db)
    def snapshot(self,db):
        self.install(db)
        row=db.execute("SELECT * FROM workspace_budget WHERE slot=1").fetchone()
        active=db.execute("SELECT count(*) FROM task WHERE status='running'").fetchone()[0]
        return {"configured":bool(row),"cap":row["cap"] if row else None,"used":row["used"] if row else None,"parallel":row["parallel"] if row else None,"active":active,"units":"admitted attempts since configuration"}
    def available(self,db):
        s=self.snapshot(db)
        return not s["configured"] or (s["used"]<s["cap"] and s["active"]<s["parallel"])
    def charge(self,db):
        if not self.available(db):raise Conflict("workspace admission exhausted")
        db.execute("UPDATE workspace_budget SET used=used+1 WHERE slot=1")
    def status(self,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:return self.snapshot(db)
