"""Reserve a portion of shared attempt capacity for explicitly designated recovery missions.

All claims still obey the original workspace and mission caps. No emergency
privilege elevation or refunds. Configuration is immutable before first use.
"""
from .core import Forbidden,Conflict,Missing
from .workspace_budget import WorkspaceBudget
class StressCapital:
    def __init__(self,k):self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS stress_capital(slot INTEGER PRIMARY KEY CHECK(slot=1),reserve INTEGER NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS recovery_mission(mission TEXT PRIMARY KEY REFERENCES mission(id))")
    def configure(self,reserve,actor):
        if actor!="operator":raise Forbidden("operator only")
        if type(reserve) is not int or reserve<1:raise ValueError("reserve")
        with self.k.tx() as db:
            self.install(db);s=WorkspaceBudget(self.k).snapshot(db)
            if not s["configured"] or reserve>=s["cap"] or s["used"] or s["active"]:raise Conflict("configure before workspace consumption")
            old=db.execute("SELECT reserve FROM stress_capital WHERE slot=1").fetchone()
            if old and old[0]!=reserve:raise Conflict("reserve immutable")
            if not old:
                db.execute("INSERT INTO stress_capital VALUES (1,?)",(reserve,))
                self.k.event(db,actor,"stress_capital.configured",{"reserve":reserve})
            return {"reserve":reserve,"units":"attempts"}
    def designate(self,mission,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db)
            if not db.execute("SELECT 1 FROM stress_capital").fetchone():raise Conflict("reserve not configured")
            if not db.execute("SELECT 1 FROM mission WHERE id=?",(mission,)).fetchone():raise Missing("mission absent")
            if db.execute("SELECT 1 FROM task WHERE mission=? AND (attempt>0 OR json_extract(spec,'$.effect')!='read')",(mission,)).fetchone():raise Conflict("only unstarted read-only recovery missions")
            if db.execute("INSERT OR IGNORE INTO recovery_mission VALUES (?)",(mission,)).rowcount:
                self.k.event(db,actor,"stress_capital.designated",{"mission":mission})
            return {"mission":mission,"designated":True}
    def allows(self,db,mission):
        self.install(db)
        row=db.execute("SELECT reserve FROM stress_capital WHERE slot=1").fetchone()
        if not row:return True
        s=WorkspaceBudget(self.k).snapshot(db)
        if not s["configured"]:raise Conflict("workspace budget absent")
        return bool(db.execute("SELECT 1 FROM recovery_mission WHERE mission=?",(mission,)).fetchone()) or s["used"]<s["cap"]-row[0]
