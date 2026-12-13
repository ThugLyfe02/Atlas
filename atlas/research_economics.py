"""Matched evaluation-call budgets for competing local search strategies."""
import itertools
from .core import canonical,digest,Conflict,Forbidden
from .factory import Factory
from .campaign import Campaign
from .experiments import OPS,transform
from .compounding import paired_gain

class ResearchEconomics:
    def __init__(self,k):self.k=k
    def compare(self,suite,cap,actor):
        if actor!="operator":raise Forbidden("operator only")
        if type(cap) is not int or not 2<=cap<=100:raise ValueError("candidate cap")
        with self.k.tx() as db:
            f=Factory(self.k);f.install(db);Campaign(self.k).install(db)
            if db.execute("SELECT 1 FROM experiment_holdout WHERE suite=?",(suite,)).fetchone():raise Conflict("holdout consumed")
            cases=f.load(db,"factory_suite",suite)["cases"]
            if any(not isinstance(c["input"],str) or not isinstance(c["expected"],str) or len(c["input"])>1000 or len(c["expected"])>3000 for c in cases):raise ValueError("bounded text corpus")
            from .novelty import Novelty
            Novelty(self.k).check(db,suite,cases)
            train=[c for c in cases if c["split"]=="train"];val=[c for c in cases if c["split"]=="validation"];hold=[c for c in cases if c["split"]=="holdout"]
            pool=[p for n in (1,2,3) for p in itertools.product(OPS,repeat=n)]
            methods={"breadth":pool[:cap],"stratified":[pool[i*(len(pool)-1)//(cap-1)] for i in range(cap)]}
            winners={}
            for method,programs in methods.items():
                def rank(p):
                    return (-sum(transform(c["input"],p)==c["expected"] for c in train),-sum(transform(c["input"],p)==c["expected"] for c in val),len(p),p)
                winners[method]=list(min(programs,key=rank))
            a,b=winners["breadth"],winners["stratified"]
            rows=[dict(id=c["id"],baseline=transform(c["input"],a)==c["expected"],candidate=transform(c["input"],b)==c["expected"],baseline_cost=len(a),candidate_cost=len(b),critical=c["critical"]) for c in hold]
            body={"suite":suite,"methods":winners,"candidate_budget_each":cap,"evaluation_calls_each":cap*(len(train)+len(val))+len(hold),"report":paired_gain(rows),"units":"evaluation calls, not actual compute or money","deployment_authorized":False}
            key=digest(body)
            db.execute("CREATE TABLE IF NOT EXISTS research_comparison(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
            db.execute("INSERT INTO research_comparison VALUES (?,?)",(key,canonical(body)))
            db.execute("INSERT INTO experiment_holdout VALUES (?,?)",(suite,canonical({"id":key,"scope":"matched search"})))
            self.k.event(db,actor,"research.compared",{"id":key,"suite":suite})
            return {"id":key,**body}
