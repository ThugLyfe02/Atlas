"""Bounded matched local capability tournament; no promotion or live execution."""
import math
from .core import digest,Forbidden,Conflict
from .treasury import Treasury
from .factory import Factory
from .campaign import Campaign
from .compounding import paired_gain
from .experiments import transform
from .conservation import check
from .governance import Governance
from .core import canonical
class Tournament:
    def __init__(self,k):self.k=k
    def run(self,token,baseline,challengers,suite):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="evaluator":raise Forbidden("evaluator only")
        if not isinstance(challengers,list) or not 2<=len(challengers)<=8 or any(not isinstance(x,str) for x in challengers) or len(set(challengers+[baseline]))!=len(challengers)+1:raise ValueError("distinct challengers required")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);t=Treasury(self.k);t.install(db);f=Factory(self.k);f.install(db);Campaign(self.k).install(db)
            if db.execute("SELECT 1 FROM experiment_holdout WHERE suite=?",(suite,)).fetchone():raise Conflict("holdout consumed")
            cases=f.load(db,"factory_suite",suite)["cases"]
            if any(not isinstance(x["input"],str) or not isinstance(x["expected"],str) or len(x["input"])>1000 or len(x["expected"])>3000 for x in cases):raise ValueError("bounded text cohort")
            fingerprints={digest(x["input"]) for x in cases}
            # Conservative global exclusion against previously consumed factory suites, including shadow and tournament reservations.
            for row in db.execute("SELECT s.id FROM factory_suite s JOIN experiment_holdout h ON s.id=h.suite"):
                if fingerprints & {digest(x["input"]) for x in f.load(db,"factory_suite",row[0])["cases"]}:raise Conflict("prior cohort overlap")
            base=t._usable(db,baseline)[0]["program"]
            from .novelty import Novelty
            Novelty(self.k).check(db,suite,cases)
            hold=[x for x in cases if x["split"]=="holdout"]
            reports=[]
            for asset in sorted(challengers):
                candidate=t._usable(db,asset)[0]["program"]
                rows=[dict(id=x["id"],baseline=transform(x["input"],base)==x["expected"],candidate=transform(x["input"],candidate)==x["expected"],baseline_cost=len(base),candidate_cost=len(candidate),critical=x["critical"]) for x in hold]
                report=paired_gain(rows);conservation=check(db,self.k,candidate,[baseline,asset])
                adjusted=min(1.,report["p_one_sided"]*len(challengers)) if "p_one_sided" in report else None
                # Use the existing superiority test, then conservatively require a family-wise exact sign-test threshold.
                wins=sum(x["candidate"] and not x["baseline"] for x in rows);losses=sum(x["baseline"] and not x["candidate"] for x in rows);n=wins+losses
                pv=sum(math.comb(n,j) for j in range(wins,n+1))/(2**n) if n else 1.
                adjusted=min(1.,pv*len(challengers))
                reports.append({"asset":asset,"report":report,"adjusted_p":adjusted,"conservation":conservation,"eligible":report["superiority_signal"] and adjusted<=.05 and conservation["passed"]})
            body={"baseline":baseline,"suite":suite,"evaluator":p,"reports":reports,"scope":"matched local programs; equal case counts, not equal actual computational cost","deployment_authorized":False}
            key=digest(body)
            db.execute("CREATE TABLE IF NOT EXISTS research_tournament(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
            db.execute("INSERT INTO research_tournament VALUES (?,?)",(key,canonical(body)))
            db.execute("INSERT INTO experiment_holdout VALUES (?,?)",(suite,canonical({"id":key,"scope":"tournament"})))
            self.k.event(db,p,"tournament.executed",{"id":key,"challengers":len(challengers)})
            return {"id":key,**body}
