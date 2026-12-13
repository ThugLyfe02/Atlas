"""Optional strict research admission: no exposed holdout input reuse.

The ledger is consulted before optimization, not inside the candidate proposer.
Only prior holdout input fingerprints are compared; historical labels and
outcomes are never supplied to the optimizer. This is exact local overlap only.
"""
from .core import digest,canonical,Conflict,Forbidden
from .factory import Factory
from .campaign import Campaign

class Novelty:
    def __init__(self,k):self.k=k
    def install(self,db):
        Factory(self.k).install(db);Campaign(self.k).install(db)
        db.execute("CREATE TABLE IF NOT EXISTS novelty_policy(slot INTEGER PRIMARY KEY CHECK(slot=1))")
    def enable(self,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db)
            if db.execute("INSERT OR IGNORE INTO novelty_policy VALUES (1)").rowcount:self.k.event(db,actor,"novelty.enabled",{})
            return {"enabled":True}
    def check(self,db,suite,cases,plan=None):
        self.install(db)
        inputs={digest(c["input"]) for c in cases}
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='allocation_trial_input'").fetchone():
            for key in inputs:
                row=db.execute("SELECT suite FROM allocation_trial_input WHERE id=?",(key,)).fetchone()
                if row and row["suite"]!=suite:raise Conflict("allocation trial input overlap")
            row=db.execute("SELECT selected FROM allocation_trial_suite WHERE suite=?",(suite,)).fetchone()
            if row and not row["selected"]:raise Conflict("unselected allocation trial opportunity")
        # Always protect preregistered cohorts, even before optional novelty policy activation.
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='methodology_plan_suite'").fetchone():
            pending=db.execute("SELECT suite,plan FROM methodology_plan_suite ORDER BY suite LIMIT 10001").fetchall()
            if len(pending)>10000:raise Conflict("preregistration history exceeds bound")
            for row in pending:
                if row["suite"]==suite:
                    if plan!=row["plan"]:raise Conflict("suite reserved for independent methodology plan")
                    continue
                prior=Factory(self.k).load(db,"factory_suite",row["suite"])["cases"]
                if inputs & {digest(c["input"]) for c in prior}:raise Conflict("preregistered methodology input overlap")
        if not db.execute("SELECT 1 FROM novelty_policy").fetchone():return
        rows=db.execute("SELECT suite FROM experiment_holdout WHERE suite!=? ORDER BY suite LIMIT 10001",(suite,)).fetchall()
        if len(rows)>10000:raise Conflict("novelty history exceeds bound")
        f=Factory(self.k)
        for row in rows:
            prior=f.load(db,"factory_suite",row[0])["cases"]
            # A previously reserved holdout must never become training material.
            # Also reject new holdouts previously exposed in any split.
            prior_hold={digest(c["input"]) for c in prior if c["split"]=="holdout"}
            new_hold={digest(c["input"]) for c in cases if c["split"]=="holdout"}
            if inputs & prior_hold or new_hold & {digest(c["input"]) for c in prior}:raise Conflict("historical evaluation input overlap")
