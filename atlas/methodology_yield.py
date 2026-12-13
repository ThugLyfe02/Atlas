"""Historical methodology provenance and observed intellectual yield.

This is attribution by immutable derivation, not causal proof of incremental
value. A subsequently revoked methodology does not erase historical outcomes
or invalidate independently reproduced assets solely by historical association.
"""
import json
from collections import defaultdict
from .core import canonical,digest,Conflict,Forbidden,Missing
from .lab import verified_events
from .treasury import Treasury
from .methodology_selection import MethodologySelection
from .methodology_registry import MethodologyRegistry

def provenance(db,k,campaign):
    selection=campaign.get("methodology_selection")
    if selection is None:return None
    if not isinstance(selection,dict) or set(selection)!={"selection","slot","generation","release","methodology"}:raise Conflict("methodology provenance schema")
    m=MethodologySelection(k);m.install(db);r=MethodologyRegistry(k)
    row=db.execute("SELECT body FROM methodology_selection WHERE id=?",(selection["selection"],)).fetchone()
    if not row:raise Missing("historical methodology selection absent")
    b=json.loads(row[0])
    if digest(b)!=selection["selection"] or any(b[x]!=selection[x] for x in ("slot","generation","release")):raise Conflict("methodology selection binding")
    release=r.load(db,"methodology_release",selection["release"])
    qualification=r.load(db,"methodology_qualification",release["qualification"])
    plan=r.load(db,"methodology_plan",qualification["plan"])
    if release["plan"]!=qualification["plan"] or not qualification["eligible"] or release["methodology"]!=selection["methodology"] or selection["methodology"]!="adaptive" or campaign.get("methodology")!="visible-trace-one-edit-v1":raise Conflict("historical methodology qualification binding")
    if campaign["baseline"]!=["identity"] or campaign.get("parent") or campaign.get("model"):raise Conflict("qualified root methodology binding")
    if type(campaign["metric_calls"]) is not int or not 0<=campaign["metric_calls"]<=campaign["budget"]:raise Conflict("campaign meter integrity")
    from .factory import Factory
    f=Factory(k);f.install(db)
    cases=f.load(db,"factory_suite",campaign["suite"])["cases"]
    shape=tuple(sum(c["split"]==s for c in cases) for s in ("train","validation","holdout"))
    shapes=set()
    for suite in plan["suites"]:
        rows=f.load(db,"factory_suite",suite)["cases"]
        shapes.add(tuple(sum(c["split"]==s for c in rows) for s in ("train","validation","holdout")))
    if shape not in shapes or campaign["budget"]!=plan["budget"]+shape[2]:raise Conflict("historical methodology envelope")
    return dict(selection)

def source_guard(db,k,nomination):
    if "methodology_selection" not in nomination:return
    row=db.execute("SELECT body FROM gepa_campaign WHERE id=?",(nomination["campaign"],)).fetchone()
    if not row:raise Missing("methodology source absent")
    campaign=json.loads(row[0])
    if digest(campaign)!=nomination["campaign"] or provenance(db,k,campaign)!=nomination["methodology_selection"] or campaign["candidate"]!=nomination["candidate"] or campaign["baseline"]!=nomination["baseline"] or campaign["suite"]!=nomination["source_suite"]:raise Conflict("methodology source mismatch")

def report(k,actor):
    if actor!="operator":raise Forbidden("operator only")
    with k.tx() as db:
        t=Treasury(k);t.install(db);m=MethodologySelection(k);m.install(db)
        groups={};campaigns={};assets={};children=defaultdict(set);usage=defaultdict(int);head="0"*64
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='gepa_campaign'").fetchone():
            rows=db.execute("SELECT id,body FROM gepa_campaign ORDER BY id LIMIT 10001").fetchall()
            if len(rows)>10000:raise Conflict("methodology campaign inventory bound")
            for row in rows:
                b=json.loads(row["body"])
                if digest(b)!=row["id"]:raise Conflict("campaign integrity")
                p=provenance(db,k,b)
                if p is None:continue
                key=p["selection"];campaigns[row["id"]]=key
                a=groups.setdefault(key,{"selection":key,"release":p["release"],"slot":p["slot"],"generation":p["generation"],"campaigns":0,"eligible_campaigns":0,"evaluation_calls":0,"nominations":0,"reproductions":0,"successful_reproductions":0,"direct_assets":[]})
                a["campaigns"]+=1;a["eligible_campaigns"]+=int(b["report"]["superiority_signal"]);a["evaluation_calls"]+=b["metric_calls"]
        nominations={}
        for row in db.execute("SELECT id FROM treasury_nomination"):
            n=t.load(db,"treasury_nomination",row[0])
            key=campaigns.get(n["campaign"])
            if key:
                source_guard(db,k,n);nominations[row[0]]=key;groups[key]["nominations"]+=1
        reproductions={}
        for row in db.execute("SELECT id FROM treasury_reproduction"):
            r=t.load(db,"treasury_reproduction",row[0]);key=nominations.get(r["nomination"])
            if key:
                reproductions[row[0]]=key;groups[key]["reproductions"]+=1;groups[key]["successful_reproductions"]+=int(r["report"]["superiority_signal"])
        rows=db.execute("SELECT id FROM treasury_release ORDER BY id LIMIT 10001").fetchall()
        if len(rows)>10000:raise Conflict("methodology asset inventory bound")
        for row in rows:
            a=row[0];b=t.load(db,"treasury_release",a);assets[a]=b
            for p in b.get("parents",[]):children[p].add(a)
            key=reproductions.get(b["reproduction"])
            if key:groups[key]["direct_assets"].append(a)
        for row,p in verified_events(db):
            head=row["hash"]
            if row["kind"]=="cache.executed":
                if p["asset"] not in assets or any(type(p[x]) is not int or p[x]<0 for x in ("hits","misses")):raise Conflict("usage integrity")
                usage[p["asset"]]+=p["hits"]+p["misses"]
        for a in groups.values():
            direct=set(a["direct_assets"]);seen=set();stack=list(direct)
            while stack:
                x=stack.pop()
                if x in seen:continue
                seen.add(x);stack.extend(children[x])
            usable=[]
            for x in sorted(seen):
                try:t._usable(db,x);usable.append(x)
                except (Conflict,Missing,Forbidden):pass
            a["direct_assets"]=sorted(direct);a["descendant_assets"]=sorted(seen-direct)
            a["currently_usable_assets"]=usable
            a["observed_direct_invocations"]=sum(usage[x] for x in direct)
            a["observed_descendant_invocations"]=sum(usage[x] for x in seen-direct)
            a["usable_direct_assets_per_1000_calls"]=1000*len(direct.intersection(usable))/a["evaluation_calls"] if a["evaluation_calls"] else None
            try:m.validate(db,a["release"]);a["methodology_currently_qualified"]=True
            except (Conflict,Missing,Forbidden):a["methodology_currently_qualified"]=False
        body={"journal_head":head,"methodologies":sorted(groups.values(),key=lambda a:a["selection"]),"scope":"historical derivation and observed cache invocations; not causal or monetary ROI; descendant attribution may overlap between selections","authority":"none"}
        return {"id":digest(body),**body}
