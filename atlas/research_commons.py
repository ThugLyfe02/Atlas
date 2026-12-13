"""Content-addressed research history, including negative outcomes.

Search fingerprints bind actual task semantics, not case IDs or row order.
The commons is advisory: a negative result never forbids fresh experimentation.
Private benchmark records are not indexed or exposed here.
"""
import json
from .core import canonical,digest,Conflict,Forbidden,Missing
from .factory import Factory

def semantic_key(cases):
    return digest(sorted([{"input":c["input"],"expected":c["expected"],"split":c["split"],"critical":c["critical"]} for c in cases],key=canonical))

class ResearchCommons:
    def __init__(self,k):self.k=k
    def install(self,db):
        Factory(self.k).install(db)
        db.execute("CREATE TABLE IF NOT EXISTS research_commons(id TEXT PRIMARY KEY,engine TEXT NOT NULL,source TEXT NOT NULL,cohort TEXT NOT NULL,body TEXT NOT NULL,UNIQUE(engine,source))")
        db.execute("CREATE INDEX IF NOT EXISTS research_commons_cohort ON research_commons(cohort)")
    def register(self,db,engine,source,body):
        self.install(db)
        if engine not in ("campaign","gepa") or digest(body)!=source:raise Conflict("research receipt integrity")
        cases=Factory(self.k).load(db,"factory_suite",body["suite"])["cases"]
        cohort=semantic_key(cases)
        report=body["report"]
        if type(report["superiority_signal"]) is not bool:raise Conflict("invalid research outcome")
        record={"engine":engine,"source":source,"suite":body["suite"],"cohort":cohort,"baseline":body["baseline"],"candidate":body["candidate"],"eligible":report["superiority_signal"],"report":report,"evaluation_calls":body.get("evaluation_calls",body.get("metric_calls")),"scope":body["scope"],"authority":"none"}
        key=digest(record)
        db.execute("INSERT OR IGNORE INTO research_commons VALUES (?,?,?,?,?)",(key,engine,source,cohort,canonical(record)))
        old=db.execute("SELECT id,body FROM research_commons WHERE engine=? AND source=?",(engine,source)).fetchone()
        if old["id"]!=key or old["body"]!=canonical(record):raise Conflict("commons projection mismatch")
        return key
    def backfill(self,actor,limit=100):
        if actor!="operator":raise Forbidden("operator only")
        if type(limit) is not int or not 1<=limit<=500:raise ValueError("batch bound")
        with self.k.tx() as db:
            self.install(db);n=0
            for engine,table in (("campaign","closed_campaign"),("gepa","gepa_campaign")):
                if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():continue
                rows=db.execute("SELECT s.id,s.body FROM "+table+" s WHERE NOT EXISTS(SELECT 1 FROM research_commons c WHERE c.engine=? AND c.source=s.id) ORDER BY s.id LIMIT ?",(engine,limit-n)).fetchall()
                for row in rows:
                    self.register(db,engine,row["id"],json.loads(row["body"]));n+=1
                if n>=limit:break
            return {"indexed":n,"batch_limit":limit}
    def lookup(self,suite,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db)
            cohort=semantic_key(Factory(self.k).load(db,"factory_suite",suite)["cases"])
            records=[]
            for row in db.execute("SELECT * FROM research_commons WHERE cohort=? ORDER BY id LIMIT 101",(cohort,)):
                record=json.loads(row["body"])
                if digest(record)!=row["id"] or record["cohort"]!=row["cohort"] or record["source"]!=row["source"] or record["engine"]!=row["engine"]:raise Conflict("commons integrity")
                table={"campaign":"closed_campaign","gepa":"gepa_campaign"}[record["engine"]]
                source=db.execute("SELECT body FROM "+table+" WHERE id=?",(record["source"],)).fetchone()
                if not source or digest(json.loads(source[0]))!=record["source"]:raise Conflict("source receipt unavailable")
                records.append({"id":row["id"],**record})
            return {"cohort":cohort,"records":records[:100],"truncated":len(records)>100,"scope":"exact local semantic task match; not semantic similarity or causal evidence","advisory_only":True}
