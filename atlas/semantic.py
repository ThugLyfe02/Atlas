"""Credential-separated semantic regression on frozen structured claims.

Exact canonical comparison of required/forbidden claim IDs, not an LLM judge.
"""
import json
from .core import canonical,digest,identifier,Conflict,Forbidden,Missing
from .governance import Governance
from .compounding import paired_gain

def claims(xs):
    if not isinstance(xs,list) or len(xs)>64:raise ValueError("bounded claims")
    clean=sorted(set(identifier(x) for x in xs))
    if len(clean)!=len(xs):raise ValueError("duplicate claim")
    return clean

class Semantic:
    def __init__(self,k):self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS semantic_suite(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS semantic_case(fingerprint TEXT PRIMARY KEY,suite TEXT NOT NULL REFERENCES semantic_suite(id))")
        db.execute("CREATE TABLE IF NOT EXISTS semantic_result(suite TEXT PRIMARY KEY REFERENCES semantic_suite(id),body TEXT NOT NULL,hash TEXT NOT NULL)")
    def freeze(self,token,cases,baseline,candidate):
        g=Governance(self.k);principal,role=g.authenticate(token)
        if role!="proposer":raise Forbidden("proposer only")
        baseline=identifier(baseline);candidate=identifier(candidate)
        if baseline==candidate:raise ValueError("distinct arms")
        if not isinstance(cases,list) or not 20<=len(cases)<=2000:raise ValueError("20–2000 cases")
        ids=set();fps=set();clean=[]
        for x in cases:
            if not isinstance(x,dict) or set(x)!={"id","fingerprint","required","forbidden","critical"} or type(x["critical"]) is not bool:raise ValueError("case schema")
            i=identifier(x["id"]);fp=x["fingerprint"];r=claims(x["required"]);f=claims(x["forbidden"])
            if not isinstance(fp,str) or len(fp)!=64 or any(c not in "0123456789abcdef" for c in fp) or i in ids or fp in fps or not r or set(r)&set(f):raise ValueError("invalid case")
            ids.add(i);fps.add(fp);clean.append(dict(id=i,fingerprint=fp,required=r,forbidden=f,critical=x["critical"]))
        b=dict(proposer=principal,baseline=baseline,candidate=candidate,cases=sorted(clean,key=lambda x:x["id"]))
        key=digest(b)
        with self.k.tx() as db:
            g._guard(token,principal,role)(db);self.install(db)
            if db.execute("SELECT 1 FROM semantic_suite WHERE id=?",(key,)).fetchone():return key
            for fp in fps:
                if db.execute("SELECT 1 FROM semantic_case WHERE fingerprint=?",(fp,)).fetchone():raise Conflict("case fingerprint already registered")
            db.execute("INSERT INTO semantic_suite VALUES (?,?)",(key,canonical(b)))
            db.executemany("INSERT INTO semantic_case VALUES (?,?)",[(fp,key) for fp in sorted(fps)])
            self.k.event(db,principal,"semantic.frozen",{"id":key,"cases":len(clean)})
        return key
    def evaluate(self,token,suite,baseline_outputs,candidate_outputs):
        g=Governance(self.k);principal,role=g.authenticate(token)
        if role!="evaluator":raise Forbidden("evaluator only")
        with self.k.tx() as db:
            g._guard(token,principal,role)(db);self.install(db)
            r=db.execute("SELECT body FROM semantic_suite WHERE id=?",(suite,)).fetchone()
            if not r:raise Missing("suite absent")
            b=json.loads(r[0])
            if digest(b)!=suite:raise Conflict("suite integrity")
            if principal==b["proposer"]:raise Forbidden("self evaluation")
            if db.execute("SELECT 1 FROM semantic_result WHERE suite=?",(suite,)).fetchone():raise Conflict("suite consumed")
            ids={x["id"] for x in b["cases"]}
            if not isinstance(baseline_outputs,dict) or not isinstance(candidate_outputs,dict) or set(baseline_outputs)!=ids or set(candidate_outputs)!=ids:raise ValueError("matched case IDs required")
            rows=[];details=[]
            for x in b["cases"]:
                a=set(claims(baseline_outputs[x["id"]]));c=set(claims(candidate_outputs[x["id"]]));required=set(x["required"]);forbidden=set(x["forbidden"])
                def passed(v):return required<=v and not forbidden&v
                rows.append(dict(id=x["id"],baseline=passed(a),candidate=passed(c),critical=x["critical"],baseline_cost=0,candidate_cost=0))
                details.append(dict(id=x["id"],missing=sorted(required-c),forbidden=sorted(forbidden&c),unclassified=sorted(c-required-forbidden)))
            report=paired_gain(rows)
            result=dict(suite=suite,evaluator=principal,report=report,details=details,outputs_hash=digest([baseline_outputs,candidate_outputs]),trust="evaluator-attested structured claims; no raw model execution or independent extraction",deployment_authorized=False)
            h=digest(result)
            db.execute("INSERT INTO semantic_result VALUES (?,?,?)",(suite,canonical(result),h))
            self.k.event(db,principal,"semantic.evaluated",{"suite":suite,"hash":h,"critical_failures":len(report["critical_failures"])})
            return {"hash":h,**result}
