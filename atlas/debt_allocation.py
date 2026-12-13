"""Exact bounded dependency-aware qualification debt allocation.

Costs are operator estimates. Benefits are historical invocation counts, not
expected revenue. A simulated repair never changes actual asset qualification.
"""
import json
from .core import canonical,digest,Conflict,Forbidden,Missing
from .treasury import Treasury
from .lab import verified_events

def allocate(nodes,options,budget):
    if type(budget) is not int or not 1<=budget<=10**9:raise ValueError("budget")
    if not isinstance(options,dict) or not 1<=len(options)<=16:raise ValueError("1–16 recovery options")
    if not set(options)<=set(nodes) or any(type(v) is not int or not 1<=v<=10**9 for v in options.values()):raise ValueError("option cost")
    if any(nodes[a]["state"]!="unavailable" for a in options):raise Conflict("only locally unavailable assets can be selected")
    # Topological order checks the complete graph, including healthy assets.
    order=[];remaining=set(nodes)
    while remaining:
        ready=sorted(a for a in remaining if set(nodes[a]["parents"])<=set(order))
        if not ready:raise Conflict("cyclic or missing dependency")
        order.extend(ready);remaining.difference_update(ready)
    ids=sorted(options);best=None
    def coverage(selected):
        live=set()
        for a in order:
            n=nodes[a]
            if (n["state"]=="qualified" or a in selected) and set(n["parents"])<=live:live.add(a)
        return live
    baseline=coverage(set())
    for mask in range(1<<len(ids)):
        selected={a for j,a in enumerate(ids) if mask&(1<<j)}
        cost=sum(options[a] for a in selected)
        if cost>budget:continue
        live=coverage(selected)
        if not selected<=live:continue
        restored=live-baseline
        value=sum(nodes[a]["usage"] for a in restored)
        rank=(-value,-len(restored),cost,tuple(sorted(selected)))
        if best is None or rank<best[0]:best=(rank,selected,restored,cost,value)
    _,selected,restored,cost,value=best
    return {"selected":[a for a in order if a in selected],"hypothetical_restored":sorted(restored),"baseline_usable":sorted(baseline),"cost":cost,"historical_invocations_exposed":value,"budget":budget,"authority":"none"}

class DebtAllocation:
    def __init__(self,k):self.k=k
    def install(self,db):
        Treasury(self.k).install(db)
        db.execute("CREATE TABLE IF NOT EXISTS debt_allocation(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS debt_observation(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
    def snapshot(self,db):
        self.install(db);t=Treasury(self.k);nodes={}
        rows=db.execute("SELECT id FROM treasury_release ORDER BY id LIMIT 257").fetchall()
        if len(rows)>256:raise Conflict("debt inventory bound")
        for row in rows:
            a=row[0];b=t.load(db,"treasury_release",a)
            if db.execute("SELECT 1 FROM treasury_revoked WHERE id=?",(a,)).fetchone():state="revoked"
            else:
                try:t._usable_single(db,a);state="qualified"
                except (Conflict,Missing,Forbidden):state="unavailable"
            nodes[a]={"parents":b.get("parents",[]),"state":state,"usage":0}
        head="0"*64
        for row,p in verified_events(db):
            head=row["hash"]
            if row["kind"]=="cache.executed":
                if p["asset"] not in nodes or any(type(p[x]) is not int or p[x]<0 for x in ("hits","misses")):raise Conflict("usage integrity")
                nodes[p["asset"]]["usage"]+=p["hits"]+p["misses"]
        return nodes,head
    def plan(self,options,budget,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            nodes,head=self.snapshot(db)
            result=allocate(nodes,options,budget)
            body={**result,"journal_head":head,"snapshot":digest(nodes),"options":options,"scope":"counterfactual recovery under estimated costs; no authority or guaranteed recovery"}
            key=digest(body);db.execute("INSERT OR IGNORE INTO debt_allocation VALUES (?,?)",(key,canonical(body)))
            return {"id":key,**body}
    def observe(self,plan,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            nodes,head=self.snapshot(db);row=db.execute("SELECT body FROM debt_allocation WHERE id=?",(plan,)).fetchone()
            if not row:raise Missing("plan absent")
            b=json.loads(row[0])
            if digest(b)!=plan:raise Conflict("plan integrity")
            t=Treasury(self.k);restored=[]
            for a in b["hypothetical_restored"]:
                try:t._usable(db,a);restored.append(a)
                except (Conflict,Missing,Forbidden):pass
            body={"plan":plan,"journal_head":head,"observed_restored":restored,"outstanding":sorted(set(b["hypothetical_restored"])-set(restored)),"scope":"observed current qualification; no causal attribution or actual cost claim"}
            key=digest(body);db.execute("INSERT OR IGNORE INTO debt_observation VALUES (?,?)",(key,canonical(body)))
            return {"id":key,**body}
