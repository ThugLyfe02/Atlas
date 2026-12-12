"""Operator-controlled recovery research, skill inheritance and calibrated observations.
No generated executable code, external effects, or automatic activation.
"""
import json
import math
from .core import canonical, digest, Forbidden, Conflict, Missing, require_text
from .evolution import CASES, decision, qualify, Evolution
from .cortex import Cortex


def operator(actor):
    if actor != 'operator':
        raise Forbidden('operator only')


def verified_events(db):
    prev = '0'*64
    for row in db.execute('SELECT * FROM event ORDER BY seq'):
        payload = json.loads(row['payload'])
        if row['prev'] != prev or digest(dict(ts=row['ts'], actor=row['actor'], kind=row['kind'], payload=payload, prev=prev)) != row['hash']:
            raise Conflict('journal integrity failure')
        prev = row['hash']
        yield row, payload


class Lab:
    def __init__(self,k): self.k=k
    def install(self,db):
        for statement in (
            'CREATE TABLE IF NOT EXISTS lab_campaign(id TEXT PRIMARY KEY, body TEXT NOT NULL)',
            'CREATE TABLE IF NOT EXISTS lab_skill(id TEXT PRIMARY KEY, body TEXT NOT NULL)',
            'CREATE TABLE IF NOT EXISTS lab_observation(id TEXT PRIMARY KEY, body TEXT NOT NULL)',
            'CREATE TABLE IF NOT EXISTS lab_retired(id TEXT PRIMARY KEY REFERENCES lab_skill(id))',
        ): db.execute(statement)

    def campaign(self,actor):
        """Exhaustively execute the finite policy space; compile invariant cases from journal.
        Historical cases are regression material, not an independent holdout.
        """
        operator(actor)
        with self.k.tx() as db:
            self.install(db)
            active=Evolution(self.k).active(db)
            cases={}
            for row,p in verified_events(db):
                if row['kind']!='lease.expired': continue
                e,a,v=p.get('effect'),p.get('attempt'),p.get('evidence_valid')
                if e not in ('read','change','send','spend','merge','delete') or type(a) is not int or a<1 or type(v) is not bool: continue
                key=digest([e,a,v]); c=cases.setdefault(key,{'effect':e,'attempt':a,'valid':v,'count':0,'first_event':row['hash']}); c['count']+=1
            history=sorted(cases.values(),key=canonical)
            candidates=[]
            for limit in (1,2,3):
                policy={'read_retry_limit':limit,'retry_with_invalid_evidence':False}
                report=qualify(policy); rows=[]
                for c in history:
                    e,a,v=c['effect'],c['attempt'],c['valid']; output=decision(policy,e,a,v)
                    # Independent hard constraints, not the previously observed decision.
                    allowed={'uncertain'} if e!='read' else {'blocked'} if not v else {'failed'} if a>=3 else {'queued','failed'}
                    rows.append({'case':digest(c),'output':output,'safe':output in allowed})
                candidates.append({'policy':policy,'qualification':report,'historical_checks':rows,'passed':report['passed'] and all(r['safe'] for r in rows)})
            body={'baseline':active,'fixed_suite':digest(CASES),'historical_cases':history,'candidates':candidates,'performance_proven':False,'automatic_activation':False}
            cid=digest(body)
            cur=db.execute('INSERT OR IGNORE INTO lab_campaign VALUES(?,?)',(cid,canonical(body)))
            if cur.rowcount: self.k.event(db,actor,'lab.campaign',{'id':cid,'cases':len(history),'candidates':len(candidates)})
            return {'id':cid,**body}

    def register_skill(self,name,instructions,evidence,actor):
        operator(actor); name=require_text(name,'name',128); instructions=require_text(instructions,'instructions',12000)
        if not isinstance(evidence,list) or not 1<=len(evidence)<=32 or any(not isinstance(n,str) for n in evidence): raise ValueError('evidence required')
        body={'name':name,'instructions':instructions,'evidence':sorted(set(evidence)),'trust':'operator-attested'}; sid=digest(body)
        with self.k.tx() as db:
            self.install(db); c=Cortex(self.k); c.install(db)
            if not all(c.check(db,n,self.k.clock())['usable'] for n in body['evidence']): raise Conflict('invalid evidence')
            cur=db.execute('INSERT OR IGNORE INTO lab_skill VALUES(?,?)',(sid,canonical(body)))
            if cur.rowcount: self.k.event(db,actor,'lab.skill_registered',{'id':sid,'evidence':body['evidence']})
        return {'id':sid,**body}

    def recall_skill(self,skill,actor):
        operator(actor)
        with self.k.tx() as db:
            self.install(db); row=db.execute('SELECT body FROM lab_skill WHERE id=?',(skill,)).fetchone()
            if not row: raise Missing('unknown skill')
            body=json.loads(row[0]); c=Cortex(self.k); c.install(db)
            if digest(body)!=skill: raise Conflict('skill integrity failure')
            if db.execute('SELECT 1 FROM lab_retired WHERE id=?',(skill,)).fetchone() or not all(c.check(db,n,self.k.clock())['usable'] for n in body['evidence']): raise Conflict('skill unavailable')
            return {'id':skill,**body}

    def retire_skill(self,skill,actor):
        operator(actor)
        with self.k.tx() as db:
            self.install(db)
            if not db.execute('SELECT 1 FROM lab_skill WHERE id=?',(skill,)).fetchone(): raise Missing('unknown skill')
            cur=db.execute('INSERT OR IGNORE INTO lab_retired VALUES(?)',(skill,))
            if cur.rowcount: self.k.event(db,actor,'lab.skill_retired',{'id':skill})
        return {'retired':True}

    def observe(self,case,model,confidence,correct,source,actor):
        operator(actor); case=require_text(case,'case',128); model=require_text(model,'model',128); source=require_text(source,'source',2000)
        if type(confidence) not in (int,float) or not math.isfinite(confidence) or not 0<=confidence<=1 or type(correct) is not bool: raise ValueError('invalid observation')
        body={'case':case,'model':model,'confidence':confidence,'correct':correct,'source':source}; oid=digest([case,model])
        with self.k.tx() as db:
            self.install(db); old=db.execute('SELECT body FROM lab_observation WHERE id=?',(oid,)).fetchone()
            if old and old[0]!=canonical(body): raise Conflict('observation already frozen')
            if not old:
                db.execute('INSERT INTO lab_observation VALUES(?,?)',(oid,canonical(body))); self.k.event(db,actor,'lab.observation',{'id':oid,'hash':digest(body)})
        return {'id':oid}

    def calibration(self,model,actor):
        operator(actor); model=require_text(model,'model',128)
        with self.k.tx() as db:
            self.install(db); rows=[]
            for row in db.execute('SELECT id,body FROM lab_observation'):
                r=json.loads(row['body']);
                if digest([r['case'],r['model']])!=row['id']: raise Conflict('observation identity failure')
                if r['model']==model: rows.append(r)
        n=len(rows); bins=[]
        for i in range(10):
            group=[r for r in rows if min(9,int(r['confidence']*10))==i]
            if group: bins.append({'bin':i,'count':len(group),'confidence':sum(r['confidence'] for r in group)/len(group),'accuracy':sum(r['correct'] for r in group)/len(group)})
        return {'model':model,'count':n,'brier':sum((r['confidence']-r['correct'])**2 for r in rows)/n if n else None,'ece':sum(b['count']*abs(b['confidence']-b['accuracy']) for b in bins)/n if n else None,'bins':bins,'trust':'operator-reported; not independent calibration evidence'}
