import tempfile, unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from atlas.core import Kernel, Conflict, Forbidden
from atlas.evolution import Evolution, BASE, qualify
from atlas.recovery import tick, incidents
from atlas.interface import dispatch, allowed
from atlas.cortex import Cortex

class V04(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.now=1000; self.path=Path(self.tmp.name)/'state.db'; self.k=Kernel(self.path,clock=lambda:self.now); self.e=Evolution(self.k)
    def task(self,effect='read',nodes=None):
        t=dict(id='a',title='A',instruction='test',kind='research',effect=effect)
        if effect!='read': t['target']='approved target'
        if nodes: t['evidence_nodes']=nodes
        mid=self.k.submit({'goal':'test','tasks':[t]},'key','operator')['id']
        if effect!='read': self.k.decide(mid,'a',self.k.missions()[0]['tasks'][0]['spec_hash'],True,'operator')
        return self.k.claim('rakazo','rakazo',10)
    def propose(self,n): return self.e.propose({**BASE,'read_retry_limit':n},'operator')['policy_hash']
    def test_fixed_suite_and_bounds(self):
        for n in range(1,4):
            r=qualify({**BASE,'read_retry_limit':n}); self.assertTrue(r['passed']); self.assertEqual(r['cases'],48); self.assertFalse(r['performance_proven'])
        for p in ({**BASE,'read_retry_limit':4},{**BASE,'read_retry_limit':True},{**BASE,'retry_with_invalid_evidence':True},{**BASE,'shell':'anything'}):
            with self.assertRaises(ValueError): self.e.propose(p,'operator')
    def test_no_self_activation(self):
        for role in ('rakazo','infinitary'):
            for name in ('recovery_tick','recovery_incidents','evolution_status','evolution_propose','evolution_activate'):
                self.assertFalse(allowed(name,role))
                with self.assertRaises(Forbidden): dispatch(self.k,role,name,{})
    def test_live_policy_and_rollback(self):
        old=self.e.status('operator'); cid=self.propose(1); self.assertEqual(self.e.status('operator'),old)
        self.e.activate(cid,0,'test','operator'); self.task(); self.now+=10; tick(self.k)
        self.assertEqual(self.k.missions()[0]['tasks'][0]['status'],'failed')
        with self.assertRaises(Conflict): self.e.activate(old['id'],0,'stale','operator')
        self.assertEqual(self.e.activate(old['id'],1,'rollback','operator')['generation'],2)
        self.assertTrue(self.k.audit()['valid'])
    def test_concurrent_activation(self):
        candidates=[self.propose(1),self.propose(2)]
        def activate(c):
            try: self.e.activate(c,0,'test','operator'); return True
            except Conflict: return False
        with ThreadPoolExecutor(max_workers=2) as pool: self.assertEqual(sum(pool.map(activate,candidates)),1)
        self.assertEqual(self.e.status('operator')['generation'],1)
    def test_tampered_candidate(self):
        cid=self.propose(1)
        with self.k.tx() as db: db.execute("UPDATE recovery_candidate SET report='{}' WHERE id=?",(cid,))
        with self.assertRaises(Conflict): self.e.activate(cid,0,'test','operator')
    def test_unattended_expiry_and_fencing(self):
        job=self.task(); self.now+=10; self.assertEqual(tick(self.k)['new_incidents'],1)
        self.assertEqual(tick(self.k)['new_incidents'],0)
        self.assertEqual(self.k.missions()[0]['tasks'][0]['status'],'queued')
        with self.assertRaises(Conflict): self.k.renew(job['mission'],'a',job['lease'],'rakazo')
        self.assertEqual(incidents(Kernel(self.path))[0]['kind'],'lease.expired')
    def test_no_effectful_retry(self):
        self.task('send'); self.now+=10; tick(self.k)
        self.assertEqual(self.k.missions()[0]['tasks'][0]['status'],'uncertain'); self.assertIsNone(self.k.claim('rakazo','rakazo'))
    def test_expired_evidence_never_requeued(self):
        c=Cortex(self.k); node=c.add('claim','source',[],5,'operator')['id']; self.task(nodes=[node]); self.now+=10; tick(self.k)
        self.assertEqual(self.k.missions()[0]['tasks'][0]['status'],'blocked'); self.assertEqual(incidents(self.k)[0]['status'],'blocked')
    def test_concurrent_ticks_no_duplicate(self):
        self.task(); self.now+=10
        with ThreadPoolExecutor(max_workers=4) as pool: results=list(pool.map(lambda _:tick(self.k),range(4)))
        self.assertEqual(sum(r['new_incidents'] for r in results),1); self.assertEqual(len(incidents(self.k)),1)
    def test_projection_failure_no_raw_data(self):
        j=self.task(); self.k.finish(j['mission'],'a',j['lease'],'rakazo',False,[],'sensitive internal detail'); tick(self.k)
        self.assertNotIn('sensitive',str(incidents(self.k))); self.assertEqual(incidents(self.k)[0]['status'],'failed')
    def test_historical_decision_replay(self):
        from atlas.recovery import replay
        self.task(); self.now+=10; tick(self.k)
        r=replay(self.k,{**BASE,'read_retry_limit':1}); self.assertEqual(r['changed_decisions'],1); self.assertEqual(r['cases'][0]['observed'],'queued'); self.assertEqual(r['cases'][0]['proposed'],'failed'); self.assertFalse(r['performance_proven']); self.assertEqual(self.k.missions()[0]['tasks'][0]['status'],'queued')
    def test_tampered_journal_blocks_projection(self):
        self.task(); self.now+=10
        with self.k.tx() as db: db.execute("UPDATE event SET payload='{}' WHERE seq=1")
        with self.assertRaises(Conflict): tick(self.k)
        with self.k.tx() as db: self.assertEqual(db.execute('SELECT status FROM task').fetchone()[0],'running')
