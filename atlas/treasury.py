"""Authenticated reproduction of deterministic research on a fresh frozen cohort.
Separate credentials, not separate physical evaluator infrastructure. No deployment.
"""
import json
from .core import canonical,digest,Conflict,Forbidden,Missing
from .factory import Factory
from .campaign import Campaign
from .experiments import transform
from .compounding import paired_gain,Compounding
from .governance import Governance
from .cortex import Cortex

class Treasury:
    def __init__(self,k): self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS treasury_nomination(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS treasury_reproduction(id TEXT PRIMARY KEY, nomination TEXT NOT NULL UNIQUE REFERENCES treasury_nomination(id),suite TEXT NOT NULL UNIQUE,body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS treasury_release(id TEXT PRIMARY KEY, reproduction TEXT NOT NULL UNIQUE REFERENCES treasury_reproduction(id),body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS treasury_revoked(id TEXT PRIMARY KEY REFERENCES treasury_release(id))")
    def load(self,db,table,key):
        if table not in ("treasury_nomination","treasury_reproduction","treasury_release"): raise ValueError("invalid table")
        r=db.execute("SELECT body FROM "+table+" WHERE id=?",(key,)).fetchone()
        if not r: raise Missing("treasury record absent")
        b=json.loads(r[0])
        if digest(b)!=key: raise Conflict("treasury record integrity")
        return b
    def nominate(self,token,campaign,parents=None,conserve=False):
        g=Governance(self.k); principal,role=g.authenticate(token)
        if role!="proposer": raise Forbidden("proposer only")
        if type(conserve) is not bool: raise ValueError("conserve flag")
        parents=[] if parents is None else parents
        if not isinstance(parents,list) or len(parents)>1 or any(not isinstance(x,str) for x in parents): raise ValueError("one optional parent")
        with self.k.tx() as db:
            g._guard(token,principal,role)(db); self.install(db); Campaign(self.k).install(db)
            r=db.execute("SELECT body FROM closed_campaign WHERE id=?",(campaign,)).fetchone()
            source="local-campaign"
            if not r and db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='gepa_campaign'").fetchone():
                r=db.execute("SELECT body FROM gepa_campaign WHERE id=?",(campaign,)).fetchone()
                source="gepa"
            if not r and db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='linker_trial'").fetchone():
                r=db.execute("SELECT body FROM linker_trial WHERE id=?",(campaign,)).fetchone()
                source="linker"
            if not r and db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='antibody_repair'").fetchone():
                r=db.execute("SELECT body FROM antibody_repair WHERE id=?",(campaign,)).fetchone()
                source="antibody"
            if not r: raise Missing("campaign absent")
            b=json.loads(r[0])
            if source=="antibody":
                if parents: raise Conflict("repair is a new root, not a live dependency")
                if digest(b)!=campaign or not b["report"] or not b["report"]["superiority_signal"]: raise Conflict("repair ineligible")
                from .antibody import Antibody
                historical=Antibody(self.k).historical(db,b["asset"])
                if sorted(b["regressions"])!=sorted(i for i,_ in historical): raise Conflict("repair regression corpus changed")
                if not all(transform(c["input"],b["candidate"])==c["expected"] for _,c in historical): raise Conflict("regression failed")
                body={"campaign":campaign,"proposer":principal,"baseline":b["baseline"],"candidate":b["candidate"],"source_suite":b["suite"],"source_evaluator":b["evaluator"],"repaired_from":b["asset"],"regressions":b["regressions"],"optimizer":"antibody","authority":"none"}
                if conserve: body["conserve"]=True
                nid=digest(body)
                cur=db.execute("INSERT OR IGNORE INTO treasury_nomination VALUES (?,?)",(nid,canonical(body)))
                if cur.rowcount:self.k.event(db,principal,"treasury.nominated",{"id":nid})
                return nid
            if source=="linker":
                if digest(b)!=campaign or not b["research_eligible"]: raise Conflict("composition ineligible")
                if parents and parents!=b["assets"]: raise Conflict("composition parents fixed by receipt")
                parents=b["assets"]
                programs=[self._usable(db,a)[0]["program"] for a in parents]
                if [s for program in programs for s in program]!=b["candidate"]: raise Conflict("composition mismatch")
                body={"campaign":campaign,"proposer":principal,"baseline":programs[0],"baselines":programs,"candidate":b["candidate"],"source_suite":b["suite"],"source_evaluator":b["evaluator"],"parents":parents,"optimizer":"linker","authority":"none"}
                if conserve: body["conserve"]=True
                nid=digest(body)
                cur=db.execute("INSERT OR IGNORE INTO treasury_nomination VALUES (?,?)",(nid,canonical(body)))
                if cur.rowcount:self.k.event(db,principal,"treasury.nominated",{"id":nid})
                return nid
            if digest(b)!=campaign or not b["report"]["superiority_signal"]: raise Conflict("campaign ineligible")
            if source=="gepa" and b.get("parent"):
                if parents and parents!=[b["parent"]]:raise Conflict("optimizer parent mismatch")
                parents=[b["parent"]];conserve=True
                from .conservation import constraints
                if digest(sorted(constraints(db,self.k,parents)))!=b["regression_corpus"]:raise Conflict("optimizer regression corpus stale")
            for parent in parents:
                pb,_,_=self._usable(db,parent)
                if b["baseline"]!=pb["program"]: raise Conflict("campaign baseline must equal parent program")
            body={"campaign":campaign,"proposer":principal,"baseline":b["baseline"],"candidate":b["candidate"],"source_suite":b["suite"],"authority":"none"}
            if source=="gepa":
                body["optimizer"]="gepa"
                if b.get("methodology_selection") is not None:
                    from .methodology_yield import provenance
                    body["methodology_selection"]=provenance(db,self.k,b)
            if parents: body["parents"]=parents
            if conserve: body["conserve"]=True
            nid=digest(body)
            cur=db.execute("INSERT OR IGNORE INTO treasury_nomination VALUES (?,?)",(nid,canonical(body)))
            if cur.rowcount:self.k.event(db,principal,"treasury.nominated",{"id":nid})
            return nid
    def _prepare_reproduction(self,db,principal,nomination,suite,reservation=None):
        self.install(db); f=Factory(self.k);f.install(db);Campaign(self.k).install(db)
        db.execute("CREATE TABLE IF NOT EXISTS treasury_pending(nomination TEXT PRIMARY KEY REFERENCES treasury_nomination(id),suite TEXT UNIQUE NOT NULL)")
        n=self.load(db,"treasury_nomination",nomination)
        from .methodology_yield import source_guard
        source_guard(db,self.k,n)
        if principal in (n["proposer"],n.get("source_evaluator")): raise Forbidden("independent fresh reproduction required")
        for parent in n.get("parents",[]): self._usable(db,parent)
        if n.get("optimizer")=="antibody":
            from .antibody import Antibody
            repair=Antibody(self.k); historical=repair.historical(db,n["repaired_from"])
            if sorted(n["regressions"])!=sorted(i for i,_ in historical): raise Conflict("repair regression corpus changed")
            if not all(transform(c["input"],n["candidate"])==c["expected"] for _,c in historical): raise Conflict("regression failed")
            repair.exclude(db,n["repaired_from"],suite,historical)
        conservation=None
        if n.get("conserve"):
            from .conservation import check
            sources=n.get("parents",[])+([n["repaired_from"]] if n.get("repaired_from") else [])
            conservation=check(db,self.k,n["candidate"],sources)
            if not conservation["cases"] or not conservation["passed"]: raise Conflict("critical competency conservation failed")
            from .conservation import constraints
            regression_inputs={digest(c["input"]) for c in constraints(db,self.k,sources).values()}
            if regression_inputs & {digest(c["input"]) for c in f.load(db,"factory_suite",suite)["cases"]}:raise Conflict("historical regression overlap")
        if suite==n["source_suite"]: raise Conflict("fresh cohort required")
        original=f.load(db,"factory_suite",n["source_suite"])["cases"]
        new=f.load(db,"factory_suite",suite)["cases"]
        inputs={digest(c["input"]) for c in new}
        if {digest(c["input"]) for c in original}&inputs: raise Conflict("source cohort overlap")
        for parent in n.get("parents",[]):
            for ancestor in self._lineage(db,parent):
                _,ar,an=self._usable_single(db,ancestor)
                prior={ar["suite"],an["source_suite"]}
                for table in ("frontier_trial","meta_ablation","reuse_trial"):
                    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():
                        prior.update(x[0] for x in db.execute("SELECT suite FROM "+table+" WHERE asset=?",(ancestor,)))
                from .cohort import linked_suites
                prior.update(linked_suites(db,ancestor))
                for sid in prior:
                    if inputs & {digest(c["input"]) for c in f.load(db,"factory_suite",sid)["cases"]}: raise Conflict("ancestor cohort overlap")
        reserved=db.execute("SELECT report FROM experiment_holdout WHERE suite=?",(suite,)).fetchone()
        if reservation is None and reserved:raise Conflict("holdout consumed")
        if reservation is not None and (not reserved or json.loads(reserved[0])!=reservation):raise Conflict("evaluation reservation lost")
        pending=db.execute("SELECT suite FROM treasury_pending WHERE nomination=?",(nomination,)).fetchone()
        if reservation is None and pending:raise Conflict("nomination already reserved")
        if reservation is not None and (not pending or pending[0]!=suite):raise Conflict("nomination reservation lost")
        if db.execute("SELECT 1 FROM treasury_reproduction WHERE nomination=?",(nomination,)).fetchone(): raise Conflict("nomination already evaluated")
        if reservation is None:
            from .novelty import Novelty
            Novelty(self.k).check(db,suite,new)
        hold=[c for c in new if c["split"]=="holdout"]
        return n,hold,conservation
    def _evaluate_reproduction(self,principal,nomination,suite,n,hold,conservation,isolated):
        rows=[dict(id=c["id"],baseline=transform(c["input"],n["baseline"])==c["expected"],candidate=transform(c["input"],n["candidate"])==c["expected"],baseline_cost=len(n["baseline"]),candidate_cost=len(n["candidate"]),critical=c["critical"]) for c in hold]
        process_receipt=None
        if isolated:
            from .evaluator_process import run
            programs=[n["baseline"],n["candidate"]]+(n["baselines"][1:] if n.get("optimizer")=="linker" else [])
            process_receipt=run(programs,hold)
            for row,result in zip(rows,process_receipt["results"]):
                if result["correct"][:2]!=[row["baseline"],row["candidate"]]:raise Conflict("independent process disagreement")
        report=paired_gain(rows)
        comparisons=[]
        if n.get("optimizer")=="linker":
            for index,program in enumerate(n["baselines"]):
                comparison_rows=[dict(row,baseline=transform(c["input"],program)==c["expected"],baseline_cost=len(program)) for row,c in zip(rows,hold)]
                if process_receipt and any(result["correct"][0 if index==0 else index+1]!=row["baseline"] for row,result in zip(comparison_rows,process_receipt["results"])):raise Conflict("independent component disagreement")
                comparison=paired_gain(comparison_rows)
                comparisons.append(comparison)
            report["superiority_signal"]=all(x["superiority_signal"] and x["p_one_sided"]<=.05/len(comparisons) for x in comparisons)
        b={"nomination":nomination,"suite":suite,"evaluator":principal,"rows":rows,"report":report,"scope":"deterministic local reproduction","cost_units":"transform steps","deployment_authorized":False}
        if comparisons: b["component_comparisons"]=comparisons
        if process_receipt is not None:b["process_reproduction"]={"request":process_receipt["request"],"receipt":digest(process_receipt),"scope":"same-host subprocess cross-check; not independent host"}
        if conservation is not None: b["conservation"]=conservation
        return b
    def _settle_reproduction(self,db,b,reservation=None):
        rid=digest(b);nomination=b["nomination"];suite=b["suite"]
        db.execute("INSERT INTO treasury_reproduction VALUES (?,?,?,?)",(rid,nomination,suite,canonical(b)))
        payload=canonical({"id":rid,"scope":b["scope"]})
        if reservation is None:
            db.execute("INSERT INTO experiment_holdout VALUES (?,?)",(suite,payload))
        else:
            db.execute("UPDATE experiment_holdout SET report=? WHERE suite=?",(payload,suite))
            db.execute("DELETE FROM treasury_pending WHERE nomination=?",(nomination,))
        self.k.event(db,b["evaluator"],"treasury.reproduced",{"id":rid,"eligible":b["report"]["superiority_signal"]})
        return {"id":rid,**b}
    def reproduce(self,token,nomination,suite,isolated=False):
        if type(isolated) is not bool:raise ValueError("isolated flag")
        g=Governance(self.k);principal,role=g.authenticate(token)
        if role!="evaluator":raise Forbidden("evaluator only")
        guard=g._guard(token,principal,role)
        with self.k.tx() as db:
            guard(db)
            n,hold,conservation=self._prepare_reproduction(db,principal,nomination,suite)
            if not isolated:
                return self._settle_reproduction(db,self._evaluate_reproduction(principal,nomination,suite,n,hold,conservation,False))
            import secrets
            reservation={"scope":"Treasury reserved holdout","reservation":secrets.token_hex(32),"nomination":nomination,"evaluator":principal}
            db.execute("INSERT INTO treasury_pending VALUES (?,?)",(nomination,suite))
            db.execute("INSERT INTO experiment_holdout VALUES (?,?)",(suite,canonical(reservation)))
            self.k.event(db,principal,"treasury.reserved",{"suite":suite,"nomination":nomination,"reservation":reservation["reservation"]})
        try:
            b=self._evaluate_reproduction(principal,nomination,suite,n,hold,conservation,True)
            with self.k.tx() as db:
                guard(db)
                current=self._prepare_reproduction(db,principal,nomination,suite,reservation)
                if current!=(n,hold,conservation):raise Conflict("qualification inputs changed")
                return self._settle_reproduction(db,b,reservation)
        except BaseException:
            with self.k.tx() as db:
                row=db.execute("SELECT report FROM experiment_holdout WHERE suite=?",(suite,)).fetchone()
                if row and json.loads(row[0])==reservation:
                    db.execute("UPDATE experiment_holdout SET report=? WHERE suite=?",(canonical({**reservation,"scope":"Treasury failed; holdout retired"}),suite))
                    db.execute("DELETE FROM treasury_pending WHERE nomination=? AND suite=?",(nomination,suite))
                    self.k.event(db,principal,"treasury.failed",{"suite":suite,"nomination":nomination})
            raise
    def release(self,token,reproduction,evidence,sealed_receipt=None,sealed_receipts=None):
        g=Governance(self.k); principal,role=g.authenticate(token)
        if role!="release": raise Forbidden("release only")
        if not isinstance(evidence,list) or not 1<=len(evidence)<=32 or any(not isinstance(x,str) for x in evidence): raise ValueError("evidence required")
        with self.k.tx() as db:
            g._guard(token,principal,role)(db);self.install(db)
            r=self.load(db,"treasury_reproduction",reproduction)
            n=self.load(db,"treasury_nomination",r["nomination"])
            from .methodology_yield import source_guard
            source_guard(db,self.k,n)
            if principal in (n["proposer"],r["evaluator"],n.get("source_evaluator")): raise Forbidden("separate release authority required")
            if not r["report"]["superiority_signal"]: raise Conflict("reproduction failed")
            if n.get("conserve"):
                from .conservation import check
                sources=n.get("parents",[])+([n["repaired_from"]] if n.get("repaired_from") else [])
                conservation=check(db,self.k,n["candidate"],sources)
                if not conservation["passed"] or conservation!=r.get("conservation"): raise Conflict("conservation corpus changed")
            for parent in n.get("parents",[]): self._usable(db,parent)
            c=Cortex(self.k);c.install(db)
            if not all(c.check(db,x,self.k.clock())["usable"] for x in evidence): raise Conflict("evidence unavailable")
            b={"reproduction":reproduction,"release_principal":principal,"evidence":sorted(set(evidence)),"program":n["candidate"],"authority":"none","deployment_authorized":False}
            if n.get("parents"): b["parents"]=n["parents"]
            if n.get("optimizer")=="antibody":
                from .antibody import Antibody
                historical=Antibody(self.k).historical(db,n["repaired_from"])
                if sorted(n["regressions"])!=sorted(i for i,_ in historical): raise Conflict("repair regression corpus changed")
                if not all(transform(x["input"],n["candidate"])==x["expected"] for _,x in historical): raise Conflict("regression failed")
                b["repaired_from"]=n["repaired_from"]
            from .sealed_evaluation import SealedEvaluation
            if sealed_receipt is not None and sealed_receipts is not None:raise ValueError("choose one receipt form")
            receipts=sealed_receipts if sealed_receipts is not None else ([sealed_receipt] if sealed_receipt is not None else [])
            SealedEvaluation(self.k).require_quorum(db,r["nomination"],receipts,principal)
            if sealed_receipt is not None:b["sealed_receipt"]=sealed_receipt
            if sealed_receipts is not None:b["sealed_receipts"]=sorted(receipts)
            aid=digest(b)
            old=db.execute("SELECT id FROM treasury_release WHERE reproduction=?",(reproduction,)).fetchone()
            if old:
                if old[0]!=aid: raise Conflict("release already recorded")
                if db.execute("SELECT 1 FROM treasury_revoked WHERE id=?",(aid,)).fetchone(): raise Conflict("release revoked")
                return aid
            db.execute("INSERT INTO treasury_release VALUES (?,?,?)",(aid,reproduction,canonical(b)))
            self.k.event(db,principal,"treasury.released",{"id":aid,"reproduction":reproduction})
            return aid
    def _usable_single(self,db,asset):
        b=self.load(db,"treasury_release",asset)
        if db.execute("SELECT 1 FROM treasury_revoked WHERE id=?",(asset,)).fetchone(): raise Conflict("asset revoked")
        r=self.load(db,"treasury_reproduction",b["reproduction"])
        n=self.load(db,"treasury_nomination",r["nomination"])
        from .methodology_yield import source_guard
        source_guard(db,self.k,n)
        c=Cortex(self.k);c.install(db)
        if not all(c.check(db,x,self.k.clock())["usable"] for x in b["evidence"]): raise Conflict("evidence unavailable")
        if b["program"]!=n["candidate"] or not r["report"]["superiority_signal"]: raise Conflict("qualification mismatch")
        if b.get("parents",[])!=n.get("parents",[]): raise Conflict("lineage mismatch")
        from .sealed_evaluation import SealedEvaluation
        receipts=b.get("sealed_receipts",[b["sealed_receipt"]] if b.get("sealed_receipt") else [])
        from .qualification_renewal import QualificationRenewal
        _,receipts=QualificationRenewal(self.k).current(db,asset,receipts)
        SealedEvaluation(self.k).require_quorum(db,r["nomination"],receipts,b["release_principal"])
        if n.get("conserve"):
            from .conservation import check
            sources=n.get("parents",[])+([n["repaired_from"]] if n.get("repaired_from") else [])
            current=check(db,self.k,b["program"],sources)
            if not current["passed"] or current!=r.get("conservation"): raise Conflict("conservation qualification stale")
        return b,r,n
    def _lineage(self,db,asset):
        seen=set(); active=set(); stack=[(asset,False)]
        while stack:
            x,exit_node=stack.pop()
            if exit_node:
                active.remove(x);seen.add(x);continue
            if x in active: raise Conflict("cyclic lineage")
            if x in seen: continue
            if len(seen)+len(active)>=1000: raise Conflict("excessive lineage")
            active.add(x)
            b,_,_=self._usable_single(db,x)
            stack.append((x,True))
            stack.extend((p,False) for p in b.get("parents",[]))
        return sorted(seen)
    def _usable(self,db,asset):
        self._lineage(db,asset)
        return self._usable_single(db,asset)
    def recall(self,asset,actor):
        if actor!="operator": raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db);b,r,n=self._usable(db,asset)
            return {"id":asset,**b,"qualification":r["report"],"scope":r["scope"],"lineage":self._lineage(db,asset)}
    def inventory(self,actor):
        if actor!="operator": raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db)
            c=Cortex(self.k);c.install(db)
            out=[]
            for row in db.execute("SELECT id FROM treasury_release ORDER BY rowid DESC LIMIT 100"):
                aid=row["id"];b=self.load(db,"treasury_release",aid)
                r=self.load(db,"treasury_reproduction",b["reproduction"])
                n=self.load(db,"treasury_nomination",r["nomination"])
                revoked=bool(db.execute("SELECT 1 FROM treasury_revoked WHERE id=?",(aid,)).fetchone())
                try: self._usable(db,aid); usable=True
                except Conflict: usable=False
                out.append({"id":aid,"campaign":n["campaign"],"usable":usable,"program":b["program"],"qualification":r["report"],"scope":r["scope"]})
            return out
    def revoke(self,asset,actor):
        if actor!="operator": raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db);self.load(db,"treasury_release",asset)
            cur=db.execute("INSERT OR IGNORE INTO treasury_revoked VALUES (?)",(asset,))
            if cur.rowcount:self.k.event(db,actor,"treasury.revoked",{"id":asset})
        return {"revoked":True}
