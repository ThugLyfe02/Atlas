"""Content-addressed package inventory and historical blast-radius analysis.

No private claims, case contents, inputs, or signing secrets leave this report.
Historical dependency records are inspected even if their qualification is revoked.
"""
import json
from .core import digest,Conflict,Forbidden,Missing
from .intelligence_packages import IntelligencePackages,matches
from .package_signing import PackageSigning
from .capability_compiler import CapabilityCompiler
from .compiled_execution import CompiledExecution
from .lab import verified_events

def checked_rows(db,table,limit=10000):
    rows=db.execute("SELECT * FROM "+table+" LIMIT ?",(limit+1,)).fetchall()
    if len(rows)>limit:raise Conflict("inventory bound exceeded")
    return rows

def lock_body(db,key):
    row=db.execute("SELECT body FROM intelligence_package_lock WHERE id=?",(key,)).fetchone()
    if not row:raise Missing("lock absent")
    b=json.loads(row[0])
    if digest(b)!=key or b["scope"]!="local-only" or b["authority"]!="none":raise Conflict("lock integrity")
    return b

def inventory(k,lock,actor):
    if actor!="operator":raise Forbidden("operator only")
    with k.tx() as db:
        p=IntelligencePackages(k);p.install(db);s=PackageSigning(k);s.install(db)
        b=lock_body(db,lock);chosen={};components=[]
        for item in b["packages"]:
            a=p.load(db,item["id"])
            if a["name"]!=item["name"] or a["name"] in chosen:raise Conflict("lock identity")
            chosen[a["name"]]=(item["id"],a)
            sig=db.execute("SELECT body,hash FROM package_signature WHERE package=?",(item["id"],)).fetchone()
            signing=None
            if sig:
                record=json.loads(sig["body"])
                if digest(record)!=sig["hash"] or record["statement"]["package"]!=item["id"]:raise Conflict("signature integrity")
                signing={"key":record["statement"]["key"],"receipt":sig["hash"]}
            try:p.current(db,item["id"]);usable=True
            except (Conflict,Missing,Forbidden):usable=False
            components.append({"id":item["id"],"name":a["name"],"version":a["version"],"asset":a["pin"]["asset"],"manifest":a["pin"]["manifest"],"benchmark":a["pin"]["benchmark"],"dependencies":a["dependencies"],"rights_scope":a["rights"]["scope"],"rights_evidence":a["rights"]["evidence"],"signature":signing,"currently_usable":usable})
        if p.order(b["roots"],chosen)!=[x["name"] for x in b["packages"]]:raise Conflict("lock order")
        head="0"*64
        for row,_ in verified_events(db):head=row["hash"]
        body={"format":"atlas.intelligence-bom.v1","lock":lock,"components":components,"journal_head":head,"currently_usable":all(x["currently_usable"] for x in components),"scope":"local package dependency inventory; not a complete software SBOM or independent provenance proof","authority":"none"}
        return {"id":digest(body),**body}

def impact(k,package,actor):
    if actor!="operator":raise Forbidden("operator only")
    with k.tx() as db:
        p=IntelligencePackages(k);p.install(db);p.load(db,package)
        CapabilityCompiler(k).install(db);CompiledExecution(k).install(db)
        locks=set();plans=set();qualifications=set();tasks=[]
        for row in checked_rows(db,"intelligence_package_lock"):
            b=lock_body(db,row["id"])
            if any(x["id"]==package for x in b["packages"]):locks.add(row["id"])
        for row in checked_rows(db,"compiled_plan"):
            b=json.loads(row["body"])
            if digest(b)!=row["id"]:raise Conflict("plan integrity")
            if b.get("package_lock") in locks:plans.add(row["id"])
        for row in checked_rows(db,"compiled_qualification"):
            b=json.loads(row["body"])
            if digest(b)!=row["id"] or b["plan"]!=row["plan"] or b["suite"]!=row["suite"]:raise Conflict("qualification integrity")
            if b["plan"] in plans:qualifications.add(row["id"])
        for row in checked_rows(db,"compiled_task"):
            b=json.loads(row["body"])
            if digest(b)!=row["hash"] or (b["mission"],b["task"])!=(row["mission"],row["task"]):raise Conflict("task binding integrity")
            if b["qualification"] in qualifications:
                t=k.task(db,row["mission"],row["task"])
                if b["spec_hash"]!=t["hash"] or b["plan"] not in plans:raise Conflict("task dependency integrity")
                tasks.append({"mission":row["mission"],"task":row["task"],"status":t["status"]})
        body={"package":package,"locks":sorted(locks),"plans":sorted(plans),"qualifications":sorted(qualifications),"tasks":sorted(tasks,key=lambda t:(t["mission"],t["task"])),"scope":"exact historical package references; no state mutation or remote cancellation","authority":"none"}
        return {"id":digest(body),**body}
