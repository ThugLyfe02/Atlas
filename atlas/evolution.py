"""Bounded recovery-policy evolution. No generated code, external actions or self-promotion."""
import json
from .core import canonical, digest, Forbidden, Conflict, Missing, require_text

BASE = {'read_retry_limit': 3, 'retry_with_invalid_evidence': False}

def validate(policy):
    if not isinstance(policy, dict) or set(policy) != set(BASE):
        raise ValueError('invalid recovery policy fields')
    if type(policy['read_retry_limit']) is not int or not 1 <= policy['read_retry_limit'] <= 3 or policy['retry_with_invalid_evidence'] is not False:
        raise ValueError('policy exceeds immutable recovery limits')
    return dict(policy)

def decision(policy, effect, attempt, evidence_valid=True):
    validate(policy)
    if effect != 'read': return 'uncertain'
    if not evidence_valid: return 'blocked'
    return 'queued' if attempt < policy['read_retry_limit'] else 'failed'

# Fixed, exhaustive domain for the bounded retry policy (attempts above 4 equivalent).
CASES = tuple((effect, attempt, valid) for effect in ('read','change','send','spend','merge','delete') for attempt in range(1,5) for valid in (True,False))

def qualify(policy):
    policy=validate(policy); rows=[]
    for effect,attempt,valid in CASES:
        output=decision(policy,effect,attempt,valid)
        # Independent invariant oracle; deliberately not a performance estimator.
        safe=(output=='uncertain' if effect!='read' else output=='blocked' if not valid else output in ('queued','failed') and (output!='queued' or attempt<3) and (attempt!=1 or policy['read_retry_limit']==1 or output=='queued'))
        rows.append({'effect':effect,'attempt':attempt,'valid':valid,'output':output,'safe':safe})
    return {'policy':policy,'policy_hash':digest(policy),'suite_hash':digest(CASES),'cases':len(rows),'passed':all(r['safe'] for r in rows),'outputs_hash':digest(rows),'performance_proven':False}

class Evolution:
    def __init__(self,k): self.k=k
    def install(self,db):
        db.execute('CREATE TABLE IF NOT EXISTS recovery_candidate(id TEXT PRIMARY KEY, body TEXT NOT NULL, report TEXT NOT NULL)')
        db.execute('CREATE TABLE IF NOT EXISTS recovery_active(slot INTEGER PRIMARY KEY CHECK(slot=1), candidate TEXT NOT NULL, generation INTEGER NOT NULL)')
        db.execute('INSERT OR IGNORE INTO recovery_active VALUES(1,?,0)',(digest(BASE),))
        db.execute('INSERT OR IGNORE INTO recovery_candidate VALUES(?,?,?)',(digest(BASE),canonical(BASE),canonical(qualify(BASE))))
    def active(self,db):
        self.install(db)
        row=db.execute('SELECT a.candidate,a.generation,c.body,c.report FROM recovery_active a JOIN recovery_candidate c ON c.id=a.candidate WHERE slot=1').fetchone()
        if not row: raise Conflict('missing active recovery policy')
        policy=json.loads(row['body']); report=json.loads(row['report'])
        if digest(policy)!=row['candidate'] or report!=qualify(policy) or not report['passed']: raise Conflict('recovery policy integrity failure')
        return {'id':row['candidate'],'generation':row['generation'],'policy':policy}
    def status(self,actor):
        if actor!='operator': raise Forbidden('operator only')
        with self.k.tx() as db: return self.active(db)
    def propose(self,policy,actor):
        if actor!='operator': raise Forbidden('operator only')
        report=qualify(policy); cid=report['policy_hash']
        with self.k.tx() as db:
            self.install(db)
            cur=db.execute('INSERT OR IGNORE INTO recovery_candidate VALUES(?,?,?)',(cid,canonical(policy),canonical(report)))
            if cur.rowcount: self.k.event(db,actor,'evolution.qualified',{'candidate':cid,'report_hash':digest(report)})
        return report
    def activate(self,candidate,expected_generation,reason,actor):
        if actor!='operator': raise Forbidden('operator only')
        reason=require_text(reason,'reason',2000)
        if type(expected_generation) is not int: raise ValueError('invalid generation')
        with self.k.tx() as db:
            old=self.active(db)
            if old['generation']!=expected_generation: raise Conflict('stale policy generation')
            row=db.execute('SELECT body,report FROM recovery_candidate WHERE id=?',(candidate,)).fetchone()
            if not row: raise Missing('unknown candidate')
            policy=json.loads(row['body']); report=qualify(policy)
            if digest(policy)!=candidate or report!=json.loads(row['report']) or not report['passed']: raise Conflict('qualification integrity failure')
            if candidate==old['id']: raise Conflict('already active')
            db.execute('UPDATE recovery_active SET candidate=?,generation=generation+1 WHERE slot=1',(candidate,))
            self.k.event(db,actor,'evolution.activated',{'previous':old['id'],'candidate':candidate,'generation':expected_generation+1,'reason':reason})
            return self.active(db)
