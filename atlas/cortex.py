"""Operator-controlled evidence DAG. Immutable nodes, monotonic revocation, freshness checks."""
import math
from .core import digest, canonical, require_text, Forbidden, Conflict, Missing
import json

SCHEMA='''
CREATE TABLE IF NOT EXISTS cortex_node(id TEXT PRIMARY KEY, body TEXT NOT NULL, expires REAL NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS cortex_edge(child TEXT REFERENCES cortex_node(id), parent TEXT REFERENCES cortex_node(id), PRIMARY KEY(child,parent));
CREATE INDEX IF NOT EXISTS cortex_parent ON cortex_edge(parent);
CREATE TABLE IF NOT EXISTS cortex_revoked(id TEXT PRIMARY KEY REFERENCES cortex_node(id), reason TEXT NOT NULL, at REAL NOT NULL);
'''

class Cortex:
    def __init__(self,k): self.k=k
    def install(self,db):
        for stmt in SCHEMA.split(';'):
            if stmt.strip(): db.execute(stmt)
    def _operator(self,actor):
        if actor!='operator': raise Forbidden('operator only')
    def _ancestors(self,db,node):
        return db.execute('''WITH RECURSIVE ancestors(id) AS (SELECT ? UNION SELECT e.parent FROM cortex_edge e JOIN ancestors a ON e.child=a.id) SELECT n.id,n.body,n.created,n.expires,r.reason FROM ancestors a JOIN cortex_node n ON n.id=a.id LEFT JOIN cortex_revoked r ON r.id=n.id ORDER BY n.id''',(node,)).fetchall()
    def check(self,db,node,now):
        rows=self._ancestors(db,node)
        if not any(r['id']==node for r in rows): raise Missing('unknown evidence node')
        for r in rows:
            body=json.loads(r["body"])
            edges=sorted(x[0] for x in db.execute("SELECT parent FROM cortex_edge WHERE child=?",(r["id"],)))
            if digest(body)!=r["id"] or body["parents"]!=edges or body["created"]!=r["created"] or body["created"]+body["ttl_seconds"]!=r["expires"]:
                raise Conflict("evidence integrity failure")
        blockers=[{'id':r['id'],'reason':r['reason'] or 'expired'} for r in rows if r['reason'] is not None or r['expires']<=now]
        return {'id':node,'usable':not blockers,'blockers':blockers}
    def add(self,claim,source,parents,ttl_seconds,actor):
        self._operator(actor)
        claim=require_text(claim,'claim',12000); source=require_text(source,'source',2000)
        if not isinstance(parents,list) or len(parents)>32 or any(not isinstance(p,str) for p in parents) or len(set(parents))!=len(parents): raise ValueError('invalid parents')
        if type(ttl_seconds) is not int or not 1<=ttl_seconds<=31536000: raise ValueError('invalid TTL')
        with self.k.tx() as db:
            now=self.k.clock(); self.install(db)
            for p in parents:
                if not self.check(db,p,now)['usable']: raise Conflict('parent is not usable')
            body={'claim':claim,'source':source,'parents':sorted(parents),'ttl_seconds':ttl_seconds,'created':now}
            node=digest(body)
            if db.execute('SELECT 1 FROM cortex_node WHERE id=?',(node,)).fetchone(): return {'id':node,'replayed':True}
            if db.execute('SELECT count(*) FROM cortex_node').fetchone()[0]>=10000: raise Conflict('evidence store capacity reached')
            db.execute('INSERT INTO cortex_node VALUES(?,?,?,?)',(node,canonical(body),now+ttl_seconds,now))
            db.executemany('INSERT INTO cortex_edge VALUES(?,?)',[(node,p) for p in parents])
            self.k.event(db,actor,'cortex.recorded',{'id':node,'parents':sorted(parents)})
            return {'id':node,'replayed':False}
    def revoke(self,node,reason,actor):
        self._operator(actor); reason=require_text(reason,'reason',2000)
        with self.k.tx() as db:
            self.install(db); now=self.k.clock(); self.check(db,node,now)
            old=db.execute('SELECT reason FROM cortex_revoked WHERE id=?',(node,)).fetchone()
            if old and old[0]!=reason: raise Conflict('revocation already recorded')
            if not old:
                db.execute('INSERT INTO cortex_revoked VALUES(?,?,?)',(node,reason,now)); self.k.event(db,actor,'cortex.revoked',{'id':node,'reason':reason})
            affected=[r[0] for r in db.execute('WITH RECURSIVE descendants(id) AS (SELECT ? UNION SELECT e.child FROM cortex_edge e JOIN descendants d ON e.parent=d.id) SELECT id FROM descendants ORDER BY id',(node,))]
            self.k._reconcile(db)
            return {'id':node,'affected':affected,'replayed':bool(old)}
    def status(self,node,actor):
        self._operator(actor)
        with self.k.tx() as db:
            self.install(db); result=self.check(db,node,self.k.clock()); row=db.execute('SELECT body,expires FROM cortex_node WHERE id=?',(node,)).fetchone()
            return {**result,'body':json.loads(row['body']),'expires':row['expires'],'trust':'operator-attested, not independently proven'}
