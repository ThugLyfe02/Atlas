"""Versioned local intelligence packages with immutable rights and dependency locks.

Only local reuse is supported. Rights are operator-provisioned evidence reviewed
by a release credential, not a legal opinion or authorization for external use.
"""
import json
import re
from .core import canonical,digest,identifier,Conflict,Forbidden,Missing
from .qualification_lock import QualificationLock
from .governance import Governance
from .cortex import Cortex

def version(value):
    if not isinstance(value,str) or not re.fullmatch(r"(0|[1-9][0-9]{0,3})\.(0|[1-9][0-9]{0,3})\.(0|[1-9][0-9]{0,3})",value):
        raise ValueError("canonical numeric major.minor.patch required")
    return tuple(map(int,value.split(".")))

def requirement(value):
    if not isinstance(value,dict) or set(value)!={"name","minimum","maximum"}:raise ValueError("requirement schema")
    name=identifier(value["name"])
    if version(value["minimum"])>=version(value["maximum"]):raise ValueError("empty version interval")
    return {"name":name,"minimum":value["minimum"],"maximum":value["maximum"]}

def matches(v,r):return version(r["minimum"])<=version(v)<version(r["maximum"])

class IntelligencePackages:
    def __init__(self,k):self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS intelligence_package(id TEXT PRIMARY KEY,name TEXT NOT NULL,version TEXT NOT NULL,body TEXT NOT NULL,UNIQUE(name,version))")
        db.execute("CREATE TABLE IF NOT EXISTS intelligence_package_revoked(id TEXT PRIMARY KEY REFERENCES intelligence_package(id))")
        db.execute("CREATE TABLE IF NOT EXISTS intelligence_package_lock(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
    def publish(self,token,name,release_version,asset,receipt,min_correct_bps,dependencies,rights_evidence):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="release":raise Forbidden("release credential required")
        identifier(name);version(release_version)
        if type(min_correct_bps) is not int or not 1<=min_correct_bps<=10000:raise ValueError("correctness bounds")
        if not isinstance(dependencies,list) or len(dependencies)>4:raise ValueError("dependency bound")
        deps=sorted([requirement(x) for x in dependencies],key=lambda r:r["name"])
        if name in {r["name"] for r in deps} or len({r["name"] for r in deps})!=len(deps):raise ValueError("self or duplicate dependency")
        if not isinstance(rights_evidence,list) or not 1<=len(rights_evidence)<=16 or any(not isinstance(x,str) for x in rights_evidence):raise ValueError("rights evidence")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db);c=Cortex(self.k);c.install(db)
            if not all(c.check(db,x,self.k.clock())["usable"] for x in rights_evidence):raise Conflict("rights evidence unavailable")
            pin=QualificationLock(self.k).snapshot(db,asset,receipt,min_correct_bps)
            b={"name":name,"version":release_version,"pin":pin,"dependencies":deps,"rights":{"scope":"local-only","evidence":sorted(set(rights_evidence))},"publisher":p,"authority":"none"}
            h=digest(b);old=db.execute("SELECT id FROM intelligence_package WHERE name=? AND version=?",(name,release_version)).fetchone()
            if old and old[0]!=h:raise Conflict("package version immutable")
            if not old:
                db.execute("INSERT INTO intelligence_package VALUES (?,?,?,?)",(h,name,release_version,canonical(b)))
                self.k.event(db,p,"package.published",{"id":h,"name":name,"version":release_version})
            return {"id":h,**b}
    def load(self,db,key):
        self.install(db)
        row=db.execute("SELECT * FROM intelligence_package WHERE id=?",(key,)).fetchone()
        if not row:raise Missing("package absent")
        b=json.loads(row["body"])
        if digest(b)!=key or b["name"]!=row["name"] or b["version"]!=row["version"]:raise Conflict("package integrity")
        return b
    def current(self,db,key):
        b=self.load(db,key)
        if db.execute("SELECT 1 FROM intelligence_package_revoked WHERE id=?",(key,)).fetchone():raise Conflict("package revoked")
        c=Cortex(self.k);c.install(db)
        if b["rights"]["scope"]!="local-only" or not all(c.check(db,x,self.k.clock())["usable"] for x in b["rights"]["evidence"]):raise Conflict("package rights unavailable")
        from .package_signing import PackageSigning
        PackageSigning(self.k).guard(db,key,b["publisher"])
        from .witness_quorum import WitnessQuorum
        WitnessQuorum(self.k).guard_publication(db,key)
        from .package_quorum import PackageQuorum
        PackageQuorum(self.k).guard(db,key,b["publisher"])
        p=b["pin"]
        if QualificationLock(self.k).snapshot(db,p["asset"],p["benchmark"],p["minimum_correct_bps"])!=p:raise Conflict("package qualification changed")
        return b
    def revoke(self,token,package):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="security":raise Forbidden("security credential required")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.load(db,package)
            if db.execute("INSERT OR IGNORE INTO intelligence_package_revoked VALUES (?)",(package,)).rowcount:
                self.k.event(db,p,"package.revoked",{"id":package})
            from .package_containment import contain
            return {"revoked":True,**contain(self.k,db,package,p)}
    def resolve(self,roots,actor,previous_lock=None):
        if actor!="operator":raise Forbidden("operator only")
        if not isinstance(roots,list) or not 1<=len(roots)<=4:raise ValueError("root bound")
        roots=[requirement(r) for r in roots]
        if len({r["name"] for r in roots})!=len(roots):raise ValueError("duplicate root")
        with self.k.tx() as db:
            self.install(db);visited=0;cache={};previous=None
            if previous_lock is not None:
                from .package_inventory import lock_body
                old=lock_body(db,previous_lock)
                if old["roots"]!=roots:raise Conflict("repair must preserve original root constraints and order")
                historical={}
                for item in old["packages"]:
                    b=self.load(db,item["id"])
                    if b["name"]!=item["name"] or item["name"] in historical:raise Conflict("historical lock identity")
                    historical[item["name"]]=(item["id"],b)
                if self.order(roots,historical)!=[x["name"] for x in old["packages"]]:raise Conflict("historical lock order")
                previous={name:pair[0] for name,pair in historical.items()}
            def score(chosen):
                return sum(previous.get(n)!=chosen.get(n,(None,None))[0] for n in set(previous)|set(chosen))

            def candidates(name):
                if name not in cache:
                    rows=db.execute("SELECT id,version FROM intelligence_package WHERE name=? LIMIT 65",(name,)).fetchall()
                    if len(rows)>64:raise Conflict("package version search bound")
                    valid=[]
                    for row in sorted(rows,key=lambda r:version(r["version"]),reverse=True):
                        try:valid.append((row["id"],self.current(db,row["id"])))
                        except (Conflict,Missing,Forbidden):continue
                    cache[name]=valid
                return cache[name]
            def solve(reqs,chosen):
                nonlocal visited
                visited+=1
                if visited>10000:raise Conflict("resolution search bound")
                if len({r["name"] for r in reqs})>4:return None
                for r in reqs:
                    if r["name"] in chosen and not matches(chosen[r["name"]][1]["version"],r):return None
                pending=sorted({r["name"] for r in reqs if r["name"] not in chosen})
                if not pending:
                    try:self.order(roots,chosen)
                    except Conflict:return None
                    return chosen
                name=pending[0]
                best=None
                for key,b in candidates(name):
                    if all(matches(b["version"],r) for r in reqs if r["name"]==name):
                        result=solve(reqs+b["dependencies"],{**chosen,name:(key,b)})
                        if result is not None:
                            if previous is None:return result
                            if best is None or score(result)<score(best):best=result
                            if score(best)==0:return best
                return best
            chosen=solve(roots,{})
            if chosen is None:return {"resolved":False,"reason":"no eligible compatible package set","searched":visited,"authority":"none"}
            order=self.order(roots,chosen)
            body={"roots":roots,"packages":[{"name":n,"id":chosen[n][0]} for n in order],"scope":"local-only","authority":"none"}
            key=digest(body);db.execute("INSERT OR IGNORE INTO intelligence_package_lock VALUES (?,?)",(key,canonical(body)))
            self.k.event(db,actor,"package.resolved",{"id":key,"packages":len(order)})
            report={"id":key,**body,"resolved":True}
            if previous is not None:
                report.update(previous_lock=previous_lock,changed_packages=score(chosen),searched=visited,minimum_change_proven=True,requalification_required=key!=previous_lock)
            return report
    def order(self,roots,chosen):
        active=set();seen=set();order=[]
        def visit(name):
            if name in active:raise Conflict("cyclic package graph")
            if name in seen:return
            if name not in chosen:raise Conflict("missing package")
            active.add(name)
            for r in chosen[name][1]["dependencies"]:
                if r["name"] not in chosen or not matches(chosen[r["name"]][1]["version"],r):raise Conflict("dependency version mismatch")
                visit(r["name"])
            active.remove(name);seen.add(name);order.append(name)
        for r in roots:
            if r["name"] not in chosen or not matches(chosen[r["name"]][1]["version"],r):raise Conflict("root version mismatch")
            visit(r["name"])
        if seen!=set(chosen):raise Conflict("extraneous package")
        return order
    def guard_lock(self,db,lock):
        self.install(db)
        row=db.execute("SELECT body FROM intelligence_package_lock WHERE id=?",(lock,)).fetchone()
        if not row:raise Missing("package lock absent")
        b=json.loads(row[0])
        if digest(b)!=lock or b["scope"]!="local-only" or b["authority"]!="none":raise Conflict("package lock integrity")
        chosen={}
        for item in b["packages"]:
            p=self.current(db,item["id"])
            if p["name"]!=item["name"] or p["name"] in chosen:raise Conflict("package lock identity")
            chosen[p["name"]]=(item["id"],p)
        order=self.order(b["roots"],chosen)
        if order!=[x["name"] for x in b["packages"]]:raise Conflict("package order mismatch")
        return [chosen[n][1]["pin"] for n in order]
    def compile(self,lock,actor):
        if actor!="operator":raise Forbidden("operator only")
        from .capability_compiler import CapabilityCompiler,ABI
        with self.k.tx() as db:
            pins=self.guard_lock(db,lock)
            if not 2<=len(pins)<=4 or len({p["asset"] for p in pins})!=len(pins):raise Conflict("pipeline requires distinct assets")
            CapabilityCompiler(self.k).install(db)
            body={"abi":ABI,"components":pins,"package_lock":lock,"authority":"none"}
            key=digest(body);db.execute("INSERT OR IGNORE INTO compiled_plan VALUES (?,?)",(key,canonical(body)))
            return {"id":key,**body}
    def inspect(self,lock,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            try:self.guard_lock(db,lock);usable=True
            except (Conflict,Missing,Forbidden):usable=False
            return {"lock":lock,"currently_usable":usable,"deployment_authorized":False}
