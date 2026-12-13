"""Reproduce observed counterexamples and search bounded repairs.
Historical cases constrain search; they never constitute fresh qualification.
"""
import itertools
import json
from .core import canonical,digest,Conflict,Forbidden,Missing
from .treasury import Treasury
from .factory import Factory
from .frontier import Frontier
from .governance import Governance
from .experiments import OPS,transform
from .compounding import paired_gain

class Antibody:
    def __init__(self,k):self.k=k
    def install(self,db):
        Frontier(self.k).install(db)
        db.execute("CREATE TABLE IF NOT EXISTS antibody_case(id TEXT PRIMARY KEY,asset TEXT NOT NULL REFERENCES treasury_release(id),body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS antibody_repair(id TEXT PRIMARY KEY,suite TEXT NOT NULL UNIQUE,body TEXT NOT NULL)")
    def extract(self,token,trial):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="evaluator":raise Forbidden("evaluator only")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db)
            row=db.execute("SELECT body FROM frontier_trial WHERE id=?",(trial,)).fetchone()
            if not row:raise Missing("frontier trial absent")
            b=json.loads(row[0])
            if digest(b)!=trial:raise Conflict("trial integrity")
            # Historical record can be inspected after quarantine; this is not reuse authorization.
            t=Treasury(self.k);release=t.load(db,"treasury_release",b["asset"])
            cases=Factory(self.k).load(db,"factory_suite",b["suite"])["cases"]
            byid={c["id"]:c for c in cases if c["split"]=="holdout"}
            out=[]
            for r in b["rows"]:
                c=byid[r["id"]];observed=transform(c["input"],release["program"])
                if (observed==c["expected"])!=r["candidate"]:raise Conflict("historical replay mismatch")
                if r["candidate"]:continue
                body=dict(asset=b["asset"],trial=trial,suite=b["suite"],case=c["id"],input=c["input"],expected=c["expected"],observed=observed,critical=c["critical"],scope="historical regression, not holdout")
                key=digest(body)
                if db.execute("INSERT OR IGNORE INTO antibody_case VALUES (?,?,?)",(key,b["asset"],canonical(body))).rowcount:
                    self.k.event(db,p,"antibody.extracted",{"id":key,"trial":trial})
                out.append(key)
            return {"cases":out,"count":len(out)}
    def historical(self,db,asset):
        historical=[]
        for row in db.execute("SELECT id,body FROM antibody_case WHERE asset=? ORDER BY id LIMIT 501",(asset,)):
            b=json.loads(row["body"])
            if digest(b)!=row["id"] or b["asset"]!=asset:raise Conflict("regression integrity")
            historical.append((row["id"],b))
        if not historical or len(historical)>500:raise Conflict("bounded regression corpus required")
        return historical
    def exclude(self,db,asset,suite,historical):
        t=Treasury(self.k);f=Factory(self.k);f.install(db)
        inputs={digest(c["input"]) for c in f.load(db,"factory_suite",suite)["cases"]}
        prior={b["suite"] for _,b in historical}
        seen=set();stack=[asset]
        from .cohort import linked_suites
        while stack:
            aid=stack.pop()
            if aid in seen:continue
            if len(seen)>=1000:raise Conflict("historical lineage bound")
            seen.add(aid)
            b=t.load(db,"treasury_release",aid);r=t.load(db,"treasury_reproduction",b["reproduction"]);n=t.load(db,"treasury_nomination",r["nomination"])
            prior.update((r["suite"],n["source_suite"]))
            stack.extend(b.get("parents",[]))
            if n.get("repaired_from"):stack.append(n["repaired_from"])
            for table in ("frontier_trial","meta_ablation","reuse_trial"):
                if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():
                    prior.update(x[0] for x in db.execute("SELECT suite FROM "+table+" WHERE asset=?",(aid,)))
            prior.update(linked_suites(db,aid))
            prior.update(x[0] for x in db.execute("SELECT suite FROM antibody_repair WHERE json_extract(body,'$.asset')=?",(aid,)))
        for sid in prior:
            if inputs & {digest(c["input"]) for c in f.load(db,"factory_suite",sid)["cases"]}:raise Conflict("historical cohort overlap")
    def repair(self,token,asset,suite,cap):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="evaluator":raise Forbidden("evaluator only")
        if type(cap) is not int or not 1<=cap<=258:raise ValueError("candidate budget")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db)
            t=Treasury(self.k);release=t.load(db,"treasury_release",asset)
            reproduction=t.load(db,"treasury_reproduction",release["reproduction"])
            nomination=t.load(db,"treasury_nomination",reproduction["nomination"])
            if p in (nomination["proposer"],release["release_principal"]):raise Forbidden("independent evaluator required")
            f=Factory(self.k)
            historical=self.historical(db,asset)
            cases=f.load(db,"factory_suite",suite)["cases"]
            if any(not isinstance(c["input"],str) or not isinstance(c["expected"],str) or len(c["input"])>1000 or len(c["expected"])>3000 for c in cases):raise ValueError("bounded text corpus")
            if db.execute("SELECT 1 FROM experiment_holdout WHERE suite=?",(suite,)).fetchone():raise Conflict("holdout consumed")
            self.exclude(db,asset,suite,historical)
            from .novelty import Novelty
            Novelty(self.k).check(db,suite,cases)
            train=[c for c in cases if c["split"]=="train"];val=[c for c in cases if c["split"]=="validation"];hold=[c for c in cases if c["split"]=="holdout"]
            candidates=list(itertools.islice((q for n in (1,2,3) for q in itertools.product(OPS,repeat=n)),cap))
            survivors=[q for q in candidates if all(transform(b["input"],q)==b["expected"] for _,b in historical)]
            def rank(q):
                return (-sum(transform(c["input"],q)==c["expected"] for c in train),-sum(transform(c["input"],q)==c["expected"] for c in val),len(q),q)
            candidate=list(min(survivors,key=rank)) if survivors else None
            report=None
            if candidate:
                rows=[dict(id=c["id"],baseline=transform(c["input"],release["program"])==c["expected"],candidate=transform(c["input"],candidate)==c["expected"],baseline_cost=len(release["program"]),candidate_cost=len(candidate),critical=c["critical"]) for c in hold]
                report=paired_gain(rows)
            body=dict(asset=asset,suite=suite,evaluator=p,regressions=[i for i,_ in historical],baseline=release["program"],candidate=candidate,explored=len(candidates),survivors=len(survivors),report=report,scope="bounded counterexample-guided local search",deployment_authorized=False)
            key=digest(body)
            db.execute("INSERT INTO antibody_repair VALUES (?,?,?)",(key,suite,canonical(body)))
            db.execute("INSERT INTO experiment_holdout VALUES (?,?)",(suite,canonical({"id":key,"scope":body["scope"]})))
            self.k.event(db,p,"antibody.repair",{"id":key,"survivors":len(survivors)})
            return {"id":key,**body}
    def inspect(self,repair,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db);row=db.execute("SELECT body FROM antibody_repair WHERE id=?",(repair,)).fetchone()
            if not row:raise Missing("repair absent")
            b=json.loads(row[0])
            if digest(b)!=repair:raise Conflict("repair integrity")
            return {"id":repair,**b}
