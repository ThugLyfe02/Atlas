"""Frozen, deterministic exact-output qualification. No model execution or promotion."""
import json
from .core import canonical,digest,require_text,Forbidden,Missing,Conflict
from .evaluation import compare

class Qualification:
    def __init__(self,k): self.k=k
    def install(self,db):
        db.execute('CREATE TABLE IF NOT EXISTS qualification_suite(id TEXT PRIMARY KEY, body TEXT NOT NULL)')
        db.execute('CREATE TABLE IF NOT EXISTS qualification_run(id TEXT PRIMARY KEY, suite TEXT NOT NULL REFERENCES qualification_suite(id), body TEXT NOT NULL)')
    def freeze(self,cases,actor):
        if actor!='operator': raise Forbidden('operator only')
        if not isinstance(cases,list) or not 20<=len(cases)<=2000: raise ValueError('20–2000 cases required')
        ids=set(); cleaned=[]
        for c in cases:
            if not isinstance(c,dict) or set(c)!={'id','input','expected','critical'} or type(c['critical']) is not bool: raise ValueError('invalid case')
            cid=require_text(c['id'],'case id',128)
            if cid in ids: raise ValueError('duplicate case')
            ids.add(cid)
            # Preserve exact whitespace for expected and input; compare canonical JSON values.
            if len(canonical(c).encode())>16000: raise ValueError('case too large')
            cleaned.append({**c,'id':cid})
        body=sorted(cleaned,key=lambda c:c['id']); sid=digest(body)
        with self.k.tx() as db:
            self.install(db); cur=db.execute('INSERT OR IGNORE INTO qualification_suite VALUES(?,?)',(sid,canonical(body)))
            if cur.rowcount: self.k.event(db,actor,'qualification.frozen',{'suite':sid,'cases':len(body)})
        return {'suite':sid,'cases':len(body)}
    def run(self,suite,baseline_id,candidate_id,baseline_outputs,candidate_outputs,actor):
        if actor!='operator': raise Forbidden('operator only')
        with self.k.tx() as db:
            self.install(db); row=db.execute('SELECT body FROM qualification_suite WHERE id=?',(suite,)).fetchone()
            if not row: raise Missing('unknown suite')
            cases=json.loads(row[0]); ids={c['id'] for c in cases}
            if digest(cases)!=suite: raise Conflict('suite integrity failure')
            for outputs in (baseline_outputs,candidate_outputs):
                if not isinstance(outputs,dict) or set(outputs)!=ids or len(canonical(outputs).encode())>8_000_000: raise ValueError('outputs must exactly cover frozen suite')
            observations=[]
            for c in cases:
                a=canonical(baseline_outputs[c['id']])==canonical(c['expected']); b=canonical(candidate_outputs[c['id']])==canonical(c['expected'])
                observations.append({'id':c['id'],'baseline':int(a),'candidate':int(b),'baseline_safe':a or not c['critical'],'candidate_safe':b or not c['critical']})
            report=compare(observations,baseline_id,candidate_id,digest(sorted(ids)))
            report.update(suite=suite,baseline_outputs_hash=digest(baseline_outputs),candidate_outputs_hash=digest(candidate_outputs),qualification_kind='exact-output',limitations='Operator-supplied outputs; no independent execution, sandbox, evaluator signature or automatic deployment. Critical mismatch is a hard gate, not a general safety proof.')
            rid=digest(report); cur=db.execute('INSERT OR IGNORE INTO qualification_run VALUES(?,?,?)',(rid,suite,canonical(report)))
            if cur.rowcount: self.k.event(db,actor,'qualification.scored',{'run':rid,'suite':suite,'eligible':report['eligible_for_operator_review']})
            return {'run':rid,**report}
