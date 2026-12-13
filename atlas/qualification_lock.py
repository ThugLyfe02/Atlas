"""Pin current research assurance at the mission boundary, without granting authority.

The lock is a dependency gate, not proof that a worker executed the pinned
program. It never authorizes remote execution or replaces existing policies.
"""
import json
import sys
import unicodedata
from .core import canonical,digest,Conflict,Forbidden,Missing
from .asset_manifest import manifest_in_tx
from .competence_benchmark import CompetenceBenchmark
from .treasury import Treasury
from .conservation import check

class QualificationLock:
    def __init__(self,k):self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS qualification_lock(mission TEXT PRIMARY KEY REFERENCES mission(id),body TEXT NOT NULL,hash TEXT NOT NULL)")
    def snapshot(self,db,asset,receipt,min_correct_bps):
        m=manifest_in_tx(self.k,db,asset)
        CompetenceBenchmark(self.k).install(db)
        row=db.execute("SELECT body,suite FROM competence_benchmark WHERE id=?",(receipt,)).fetchone()
        if not row:raise Missing("competence receipt absent")
        b=json.loads(row["body"])
        if digest(b)!=receipt or b["suite"]!=row["suite"] or b["asset"]!=asset:raise Conflict("benchmark binding")
        from .qualification_freshness import QualificationFreshness
        QualificationFreshness(self.k).guard(db,"competence",receipt)
        n=b["report"]["cases"];correct=b["correct"]["candidate"]
        if type(n) is not int or type(correct) is not int or not 0<=correct<=n or n<10:raise Conflict("benchmark bounds")
        a,_,_=Treasury(self.k)._usable(db,asset)
        c=check(db,self.k,a["program"],[asset])
        if not b["eligible"] or not c["passed"] or c!=b["conservation"] or b["report"]["critical_failures"] or correct*10000<min_correct_bps*n:raise Conflict("competence objective not met")
        return {"asset":asset,"manifest":m["id"],"benchmark":receipt,"minimum_correct_bps":min_correct_bps,"runtime":{"dsl":"atlas-transform-v1","python":sys.version,"unicode":unicodedata.unidata_version}}
    def bind(self,mission,asset,receipt,min_correct_bps,actor):
        if actor!="operator":raise Forbidden("operator only")
        if type(min_correct_bps) is not int or not 1<=min_correct_bps<=10000:raise ValueError("accuracy bounds")
        with self.k.tx() as db:
            self.install(db)
            if not db.execute("SELECT 1 FROM mission WHERE id=?",(mission,)).fetchone():raise Missing("mission absent")
            if db.execute("SELECT 1 FROM task WHERE mission=? AND (attempt>0 OR json_extract(spec,'$.effect')!='read')",(mission,)).fetchone():raise Conflict("only unstarted read-only missions")
            b={"mission":mission,**self.snapshot(db,asset,receipt,min_correct_bps),"authority":"none"}
            h=digest(b)
            old=db.execute("SELECT hash FROM qualification_lock WHERE mission=?",(mission,)).fetchone()
            if old and old[0]!=h:raise Conflict("lock immutable")
            if not old:
                db.execute("INSERT INTO qualification_lock VALUES (?,?,?)",(mission,canonical(b),h))
                self.k.event(db,actor,"qualification.locked",{"mission":mission,"id":h})
            return {"id":h,**b}
    def guard(self,db,mission):
        self.install(db)
        row=db.execute("SELECT body,hash FROM qualification_lock WHERE mission=?",(mission,)).fetchone()
        if not row:return None
        b=json.loads(row["body"])
        if digest(b)!=row["hash"] or b["mission"]!=mission:raise Conflict("qualification lock integrity")
        current={"mission":mission,**self.snapshot(db,b["asset"],b["benchmark"],b["minimum_correct_bps"]),"authority":"none"}
        if current!=b:raise Conflict("pinned qualification changed")
        return row["hash"]
    def status(self,mission,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db)
            if not db.execute("SELECT 1 FROM mission WHERE id=?",(mission,)).fetchone():raise Missing("mission absent")
            row=db.execute("SELECT hash FROM qualification_lock WHERE mission=?",(mission,)).fetchone()
            try:current=self.guard(db,mission);usable=current is not None
            except (Conflict,Missing,Forbidden):usable=False
            return {"mission":mission,"lock":row[0] if row else None,"currently_qualified":usable,"production_qualified":False}
