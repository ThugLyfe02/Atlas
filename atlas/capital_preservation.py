"""Prioritize actual unavailable assets by observed use and live dependency topology.

Historical repair provenance is not a live dependency. No speculative monetary
valuation, automatic release, or execution authority is inferred.
"""
from collections import defaultdict
from .core import canonical,digest,Conflict,Forbidden,Missing
from .treasury import Treasury
from .lab import verified_events
from .qualification_renewal import QualificationRenewal
from .sealed_evaluation import SealedEvaluation
from .cortex import Cortex

class CapitalPreservation:
    def __init__(self,k):self.k=k
    def install(self,db):
        Treasury(self.k).install(db)
        db.execute("CREATE TABLE IF NOT EXISTS preservation_plan(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
    def plan(self,actor,limit=100):
        if actor!="operator":raise Forbidden("operator only")
        if type(limit) is not int or not 1<=limit<=100:raise ValueError("bounded plan")
        with self.k.tx() as db:
            self.install(db);t=Treasury(self.k);c=Cortex(self.k);c.install(db)
            rows=db.execute("SELECT id FROM treasury_release ORDER BY id LIMIT 1001").fetchall()
            if len(rows)>1000:raise Conflict("preservation inventory bound")
            assets={r[0]:t.load(db,"treasury_release",r[0]) for r in rows}
            children=defaultdict(set);usage=defaultdict(int);head="0"*64
            for a,b in assets.items():
                for parent in b.get("parents",[]):
                    if parent not in assets:raise Conflict("missing live dependency")
                    children[parent].add(a)
            for row,p in verified_events(db):
                head=row["hash"]
                if row["kind"]=="cache.executed":
                    if p["asset"] not in assets or any(type(p[x]) is not int or p[x]<0 for x in ("hits","misses")):raise Conflict("usage integrity")
                    usage[p["asset"]]+=p["hits"]+p["misses"]
            states={}
            for a in assets:
                if db.execute("SELECT 1 FROM treasury_revoked WHERE id=?",(a,)).fetchone():
                    states[a]="revoked";continue
                try:t._usable_single(db,a);states[a]="locally_qualified"
                except (Conflict,Missing,Forbidden):states[a]="unavailable"
            def reachable(a):
                seen=set();stack=list(children[a])
                while stack:
                    x=stack.pop()
                    if x==a:raise Conflict("cyclic dependency")
                    if x in seen:continue
                    seen.add(x);stack.extend(children[x])
                return seen
            plans=[]
            for a,state in states.items():
                if state!="unavailable":continue
                downstream=reachable(a)
                # Count each affected asset at most once; use volume is observed, not causal value.
                plans.append({"asset":a,"direct_observed_invocations":usage[a],"downstream_assets":len(downstream),"downstream_observed_invocations":sum(usage[x] for x in downstream),"blocked_by_parents":sorted(p for p in assets[a].get("parents",[]) if states[p]!="locally_qualified")})
            plans.sort(key=lambda x:(bool(x["blocked_by_parents"]),-(x["direct_observed_invocations"]+x["downstream_observed_invocations"]),-x["downstream_assets"],x["asset"]))
            body={"journal_head":head,"inventory":len(assets),"unavailable_roots":sum(not x["blocked_by_parents"] for x in plans),"revoked":sum(v=="revoked" for v in states.values()),"items":plans[:limit],"truncated":len(plans)>limit,"scope":"structural dependencies and observed invocation volume; not causal or monetary value","authority":"none"}
            key=digest(body)
            db.execute("INSERT OR IGNORE INTO preservation_plan VALUES (?,?)",(key,canonical(body)))
            return {"id":key,**body}
