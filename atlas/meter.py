"""Conservative per-attempt inference admission. Units are requested output tokens.
Provider-reported usage is not a trusted billing or GPU meter.
"""
from .core import Forbidden, Conflict, Missing

class Meter:
    def __init__(self,k): self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS inference_cap(mission TEXT PRIMARY KEY REFERENCES mission(id), cap INTEGER NOT NULL, per_attempt INTEGER NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS inference_admission(mission TEXT NOT NULL, task TEXT NOT NULL, attempt INTEGER NOT NULL, reserved INTEGER NOT NULL, dispatched INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(mission,task,attempt), FOREIGN KEY(mission,task) REFERENCES task(mission,id))")
    def configure(self,mission,cap,per_attempt,actor):
        if actor!="operator": raise Forbidden("operator only")
        if type(cap) is not int or type(per_attempt) is not int or not 1<=per_attempt<=1500 or not per_attempt<=cap<=10**9: raise ValueError("invalid token cap")
        with self.k.tx() as db:
            self.install(db)
            if not db.execute("SELECT 1 FROM mission WHERE id=?",(mission,)).fetchone(): raise Missing("mission absent")
            old=db.execute("SELECT cap,per_attempt FROM inference_cap WHERE mission=?",(mission,)).fetchone()
            if old:
                if tuple(old)!=(cap,per_attempt): raise Conflict("cap immutable")
                return
            if db.execute("SELECT 1 FROM task WHERE mission=? AND attempt>0",(mission,)).fetchone(): raise Conflict("configure before execution")
            db.execute("INSERT INTO inference_cap VALUES(?,?,?)",(mission,cap,per_attempt))
            self.k.event(db,actor,"inference.configured",{"mission":mission,"cap":cap,"per_attempt":per_attempt})
    def configured(self,db,mission):
        self.install(db)
        return db.execute("SELECT * FROM inference_cap WHERE mission=?",(mission,)).fetchone()
    def admit(self,db,mission,task,attempt):
        cap=self.configured(db,mission)
        if not cap: raise Conflict("no cap")
        used=db.execute("SELECT coalesce(sum(reserved),0) FROM inference_admission WHERE mission=?",(mission,)).fetchone()[0]
        if used+cap["per_attempt"]>cap["cap"]: return False
        db.execute("INSERT INTO inference_admission VALUES(?,?,?,?,0)",(mission,task,attempt,cap["per_attempt"]))
        self.k.event(db,"kernel","inference.admitted",{"mission":mission,"task":task,"attempt":attempt,"reserved":cap["per_attempt"]})
        return True
    def authorize_dispatch(self,mission,task,lease,backend,principal=None):
        with self.k.tx() as db:
            t=self.k._held(db,mission,task,lease,backend,principal)
            self.install(db)
            row=db.execute("SELECT * FROM inference_admission WHERE mission=? AND task=? AND attempt=?",(mission,task,t["attempt"])).fetchone()
            if not row or row["dispatched"]: raise Conflict("missing or consumed inference reservation")
            db.execute("UPDATE inference_admission SET dispatched=1 WHERE mission=? AND task=? AND attempt=?",(mission,task,t["attempt"]))
            self.k.event(db,principal or backend,"inference.dispatched",{"mission":mission,"task":task,"attempt":t["attempt"]})
            return {"max_tokens":row["reserved"]}
    def status(self,mission,actor):
        if actor!="operator": raise Forbidden("operator only")
        with self.k.tx() as db:
            cap=self.configured(db,mission)
            if not cap: raise Missing("no cap")
            used=db.execute("SELECT coalesce(sum(reserved),0) FROM inference_admission WHERE mission=?",(mission,)).fetchone()[0]
            return {"cap":cap["cap"],"reserved":used,"remaining":cap["cap"]-used}
