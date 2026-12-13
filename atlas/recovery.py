"""Operator-triggered or periodically invoked recovery and durable incident projection."""
import argparse, json, time
from .core import Kernel, Forbidden, Conflict, digest, canonical

KINDS={'lease.expired','task.evidence_invalidated','task.blocked','task.budget_exhausted','task.completed'}

def tick(k,actor='operator'):
    if actor!='operator': raise Forbidden('operator only')
    with k.tx() as db:
        db.execute('CREATE TABLE IF NOT EXISTS recovery_cursor(slot INTEGER PRIMARY KEY CHECK(slot=1), seq INTEGER NOT NULL)')
        db.execute('INSERT OR IGNORE INTO recovery_cursor VALUES(1,0)')
        db.execute('CREATE TABLE IF NOT EXISTS recovery_incident(id TEXT PRIMARY KEY, event_seq INTEGER UNIQUE NOT NULL, body TEXT NOT NULL)')
        k._reconcile(db)
        cursor=db.execute('SELECT seq FROM recovery_cursor WHERE slot=1').fetchone()[0]
        rows=db.execute('SELECT * FROM event WHERE seq>? ORDER BY seq LIMIT 1000',(cursor,)).fetchall()
        count=0
        previous=db.execute('SELECT hash FROM event WHERE seq=?',(cursor,)).fetchone() if cursor else None
        if cursor and not previous: raise Conflict('incident cursor anchor missing')
        prev=previous[0] if previous else '0'*64
        for row in rows:
            payload=json.loads(row['payload']); kind=row['kind']
            if row['prev']!=prev or digest(dict(ts=row['ts'],actor=row['actor'],kind=kind,payload=payload,prev=prev))!=row['hash']: raise Conflict('incident source journal integrity failure')
            prev=row['hash']
            if kind not in KINDS or kind=='task.completed' and payload.get('status') not in ('failed','uncertain'): continue
            body={'event_hash':row['hash'],'kind':kind,'status':payload.get('status','blocked'),'mission':payload.get('mission'),'task':payload.get('task'),'attempt':payload.get('attempt')}
            if kind=='lease.expired':
                body.update({key:payload[key] for key in ('effect','evidence_valid','policy_id','policy_generation') if key in payload})
            # No raw prompts, outputs, credentials or speculative causal labels.
            cur=db.execute('INSERT OR IGNORE INTO recovery_incident VALUES(?,?,?)',(digest(body),row['seq'],canonical(body))); count+=cur.rowcount
        if rows: db.execute('UPDATE recovery_cursor SET seq=? WHERE slot=1',(rows[-1]['seq'],))
        return {'new_incidents':count,'scanned':len(rows),'cursor':rows[-1]['seq'] if rows else cursor,'more_possible':len(rows)==1000}

def incidents(k,actor='operator'):
    if actor!='operator': raise Forbidden('operator only')
    with k.tx() as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='recovery_incident'").fetchone(): return []
        return [{'id':r['id'],'event_seq':r['event_seq'],**json.loads(r['body'])} for r in db.execute('SELECT * FROM recovery_incident ORDER BY event_seq DESC LIMIT 100')]

def replay(k,policy,actor='operator'):
    """Re-execute historical decision inputs, not external tasks. No counterfactual outcome claims."""
    if actor!='operator': raise Forbidden('operator only')
    from .evolution import validate, decision
    policy=validate(policy); cases=[]
    for item in incidents(k,actor):
        if item['kind']!='lease.expired' or not all(key in item for key in ('effect','evidence_valid','policy_id')): continue
        proposed=decision(policy,item['effect'],item['attempt'],item['evidence_valid'])
        cases.append({'incident':item['id'],'observed':item['status'],'proposed':proposed,'changed':proposed!=item['status']})
    return {'policy_hash':digest(policy),'cases':cases,'changed_decisions':sum(c['changed'] for c in cases),'performance_proven':False,'limitations':'Latest 100 incidents only; decision replay does not establish downstream success, causal effects or optimal retry limits.'}

def main():
    p=argparse.ArgumentParser(); p.add_argument('--db',default='state/atlas.db'); p.add_argument('--interval',type=int,default=0); p.add_argument('--ticks',type=int,default=1); a=p.parse_args()
    if not 0<=a.interval<=3600 or not 1<=a.ticks<=10000 or (a.ticks>1 and a.interval<1): p.error('bounded ticks and interval required')
    k=Kernel(a.db)
    for i in range(a.ticks):
        print(json.dumps(tick(k)),flush=True)
        if i+1<a.ticks: time.sleep(a.interval)
if __name__=='__main__': main()
