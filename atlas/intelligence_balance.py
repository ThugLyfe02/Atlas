"""Non-monetary intellectual capital balance and actionable qualification debt.

Only counts records and current eligibility, never assigns speculative asset values.
"""
import json
from .core import digest,Forbidden,Conflict,Missing
from .treasury import Treasury
from .cortex import Cortex
from .intelligence_solvency import IntelligenceSolvency
from .flywheel import Flywheel
from .lab import verified_events

def report(k,actor):
    if actor!="operator":raise Forbidden("operator only")
    with k.tx() as db:
        t=Treasury(k);t.install(db);c=Cortex(k);c.install(db)
        f=Flywheel(k);f.install(db);s=IntelligenceSolvency(k);s.install(db)
        assets={"usable":0,"retired":0,"qualification_unavailable":0}
        debt=[]
        rows=db.execute("SELECT id FROM treasury_release ORDER BY id LIMIT 10001").fetchall()
        if len(rows)>10000:raise Conflict("balance inventory exceeds bound")
        for row in rows:
            aid=row[0];t.load(db,"treasury_release",aid)
            if db.execute("SELECT 1 FROM treasury_revoked WHERE id=?",(aid,)).fetchone():
                assets["retired"]+=1;continue
            try:t._usable(db,aid);assets["usable"]+=1
            except (Conflict,Missing):
                assets["qualification_unavailable"]+=1
                debt.append({"kind":"asset_requalification","reference":aid})
        for row in db.execute("SELECT * FROM flywheel_selection ORDER BY slot"):
            b=f.load(db,row["receipt"])
            if b["slot"]!=row["slot"] or b["generation"]!=row["generation"]:raise Conflict("selection projection integrity")
            try:f.current(db,row["receipt"])
            except (Conflict,Missing,Forbidden):debt.append({"kind":"selection_requalification","reference":row["receipt"]})
        for row in db.execute("SELECT mission,id FROM task WHERE status='uncertain' ORDER BY mission,id"):
            debt.append({"kind":"unreconciled_effect","reference":digest([row["mission"],row["id"]])})
        for row in db.execute("SELECT id FROM cortex_node ORDER BY id"):
            if not c.check(db,row[0],k.clock())["usable"]:
                debt.append({"kind":"unavailable_evidence","reference":row[0]})
        # Journal integrity is checked before report; the local journal is not an external anchor.
        head="0"*64
        for row,_ in verified_events(db):head=row["hash"]
        totals={}
        for d in debt:totals[d["kind"]]=totals.get(d["kind"],0)+1
        body={"journal_head":head,"asset_counts":assets,"liability_counts":totals,"liabilities":debt[:100],"liabilities_truncated":len(debt)>100,"scope":"local intellectual inventory and qualification obligations; not financial accounting","production_qualified":False}
        return {"id":digest(body),**body}
