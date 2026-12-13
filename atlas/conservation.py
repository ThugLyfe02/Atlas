"""Historical critical competencies are regression constraints, never fresh evidence."""
import json
from .core import digest,Conflict
from .factory import Factory
from .experiments import transform

def constraints(db,k,assets):
    from .treasury import Treasury
    t=Treasury(k); f=Factory(k);f.install(db)
    stack=list(assets);seen=set();cases={}
    while stack:
        a=stack.pop()
        if a in seen:continue
        if len(seen)>=1000:raise Conflict("conservation ancestry bound")
        seen.add(a)
        b=t.load(db,"treasury_release",a);r=t.load(db,"treasury_reproduction",b["reproduction"]);n=t.load(db,"treasury_nomination",r["nomination"])
        stack.extend(b.get("parents",[]))
        if n.get("repaired_from"):stack.append(n["repaired_from"])
        for sid in (n["source_suite"],r["suite"]):
            for case in f.load(db,"factory_suite",sid)["cases"]:
                if case["critical"] and transform(case["input"],b["program"])==case["expected"]:
                    key=digest([case["input"],case["expected"]])
                    cases[key]={"input":case["input"],"expected":case["expected"]}
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='antibody_case'").fetchone():
            for row in db.execute("SELECT id,body FROM antibody_case WHERE asset=?",(a,)):
                item=json.loads(row["body"])
                if digest(item)!=row["id"] or item["asset"]!=a:raise Conflict("regression integrity")
                if item["critical"]:
                    key=digest([item["input"],item["expected"]])
                    cases[key]={"input":item["input"],"expected":item["expected"]}
        from .regression_foundry import approved_constraints
        cases.update(approved_constraints(db,k,a))
        if len(cases)>5000:raise Conflict("conservation corpus bound")
    return cases

def check(db,k,program,assets):
    cases=constraints(db,k,assets)
    failed=sorted(i for i,c in cases.items() if transform(c["input"],program)!=c["expected"])
    return {"corpus":digest(sorted(cases)),"cases":len(cases),"failures":failed,"passed":not failed,"scope":"historical regression constraints only"}
