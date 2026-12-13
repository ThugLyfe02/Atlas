"""Bounded local deterministic computation reuse, never qualification evidence."""
import json
import sys
import unicodedata
from .core import canonical,digest,Conflict,Forbidden
from .treasury import Treasury
from .experiments import transform

class CognitiveCache:
    def __init__(self,k):self.k=k
    def install(self,db):
        Treasury(self.k).install(db)
        db.execute("CREATE TABLE IF NOT EXISTS cognitive_cache(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
    def execute(self,asset,inputs,actor):
        if actor!="operator":raise Forbidden("operator only")
        if not isinstance(inputs,list) or not 1<=len(inputs)<=100 or any(not isinstance(x,str) or len(x)>1000 for x in inputs):raise ValueError("bounded text inputs")
        with self.k.tx() as db:
            self.install(db)
            t=Treasury(self.k);b,r,n=t._usable(db,asset)
            # Revalidate all live dependencies before looking up any result.
            lineage=t._lineage(db,asset)
            runtime={"dsl":"atlas-transform-v1","python":sys.version,"unicode":unicodedata.unidata_version}
            fingerprint=digest({"asset":asset,"lineage":lineage,"runtime":runtime})
            outputs=[];hits=misses=0
            for value in inputs:
                key=digest([fingerprint,value])
                row=db.execute("SELECT body FROM cognitive_cache WHERE id=?",(key,)).fetchone()
                if row:
                    receipt=json.loads(row[0])
                    payload=receipt["body"]
                    if digest(payload)!=receipt["digest"] or payload["key"]!=key or payload["fingerprint"]!=fingerprint:raise Conflict("cache integrity")
                    output=payload["output"];hits+=1
                else:
                    output=transform(value,b["program"]);misses+=1
                    payload={"key":key,"fingerprint":fingerprint,"output":output}
                    if db.execute("SELECT count(*) FROM cognitive_cache").fetchone()[0]>=10000:
                        db.execute("DELETE FROM cognitive_cache WHERE rowid IN (SELECT rowid FROM cognitive_cache ORDER BY rowid LIMIT 100)")
                    db.execute("INSERT INTO cognitive_cache VALUES (?,?)",(key,canonical({"body":payload,"digest":digest(payload)})))
                outputs.append(output)
            self.k.event(db,actor,"cache.executed",{"asset":asset,"hits":hits,"misses":misses})
            return {"outputs":outputs,"hits":hits,"misses":misses,"transform_steps_avoided":hits*len(b["program"]),"scope":"exact local deterministic reuse; not wall time or monetary savings","qualification_authorized":False}
