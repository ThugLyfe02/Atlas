"""Current institutional competence inventory, without invented aggregate intelligence scores."""
from .core import digest,Forbidden,Conflict,Missing
from .treasury import Treasury
from .flywheel import Flywheel
from .cortex import Cortex
def report(k,actor):
    if actor!="operator":raise Forbidden("operator only")
    with k.tx() as db:
        t=Treasury(k);t.install(db);f=Flywheel(k);f.install(db);c=Cortex(k);c.install(db)
        assets={"total":0,"usable":0,"unusable":0}
        for row in db.execute("SELECT id FROM treasury_release"):
            assets["total"]+=1
            try:t._usable(db,row[0]);assets["usable"]+=1
            except (Conflict,Missing):assets["unusable"]+=1
        selected={"total":0,"usable":0,"unusable":0}
        for row in db.execute("SELECT * FROM flywheel_selection"):
            selected["total"]+=1
            b=f.load(db,row["receipt"])
            if b["slot"]!=row["slot"] or b["generation"]!=row["generation"]:raise Conflict("selection projection mismatch")
            try:f.current(db,row["receipt"]);selected["usable"]+=1
            except (Conflict,Missing):selected["unusable"]+=1
        expiry=[]
        for row in db.execute("SELECT id,expires FROM cortex_node ORDER BY expires,id"):
            remaining=row["expires"]-k.clock()
            if 0<remaining<=86400 and c.check(db,row["id"],k.clock())["usable"]:
                expiry.append({"evidence":row["id"],"expires":row["expires"]})
        body={"treasury":assets,"selections":selected,"evidence_expiring_within_24h":expiry[:100],"expiry_count":len(expiry),"scope":"current local inventory and known expiry; not predicted quality or economic value","production_qualified":False}
        return {"id":digest(body),**body}
