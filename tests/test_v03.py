import tempfile, unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from atlas.core import Kernel, Conflict, Forbidden
from atlas.cortex import Cortex
from atlas.interface import dispatch

class V03(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.now=1000; self.k=Kernel(Path(self.tmp.name)/'test.db',clock=lambda:self.now); self.c=Cortex(self.k)
    def node(self,parents=(),ttl=60,claim='claim'):
        return self.c.add(claim,'operator evidence',list(parents),ttl,'operator')['id']
    def task(self,id,**kwargs):
        return dict(id=id,title=id,instruction='analyze',kind='research',effect='read',**kwargs)
    def mission(self,tasks,**kwargs):
        return self.k.submit(dict(goal='test',tasks=tasks,**kwargs),'key','operator')['id']
    def claim(self): return self.k.claim('rakazo','rakazo',10)
    def finish(self,j): return self.k.finish(j['mission'],j['task']['id'],j['lease'],'rakazo',True,[dict(source='test',observation='test')],'done')
    def test_diamond_invalidation(self):
        a=self.node(); b=self.node([a],claim='b'); c=self.node([a],claim='c'); d=self.node([b,c],claim='d'); unrelated=self.node(claim='other')
        self.assertEqual(set(self.c.revoke(a,'disproved','operator')['affected']),{a,b,c,d})
        self.assertFalse(self.c.status(d,'operator')['usable']); self.assertTrue(self.c.status(unrelated,'operator')['usable'])
        self.assertTrue(self.k.audit()['valid'])
    def test_expiration_inheritance(self):
        a=self.node(ttl=5); b=self.node([a]); self.now+=5
        self.assertFalse(self.c.status(b,'operator')['usable'])
        with self.assertRaises(Conflict): self.node([b])
    def test_queued_descendant_of_completed_task_blocked(self):
        a=self.node(); self.mission([self.task('a',evidence_nodes=[a]),self.task('b',depends_on=['a'])]); self.finish(self.claim())
        self.c.revoke(a,'wrong','operator'); self.assertIsNone(self.claim()); self.assertEqual([t['status'] for t in self.k.missions()[0]['tasks']],['done','blocked'])
    def test_running_revoked_lease_fenced(self):
        a=self.node(); self.mission([self.task('a',evidence_nodes=[a])]); j=self.claim(); self.c.revoke(a,'wrong','operator')
        with self.assertRaises(Conflict): self.finish(j)
    def test_expiry_before_finish(self):
        a=self.node(ttl=2); self.mission([self.task('a',evidence_nodes=[a])]); j=self.claim(); self.now+=2
        with self.assertRaises(Conflict): self.finish(j)
        self.assertEqual(self.k.missions()[0]['tasks'][0]['status'],'blocked')
    def test_expiry_before_verification(self):
        a=self.node(ttl=2); mid=self.mission([self.task('a',evidence_nodes=[a],verify=True)]); self.finish(self.claim()); t=self.k.missions()[0]['tasks'][0]; self.now+=2
        with self.assertRaises(Conflict): self.k.verify_result(mid,'a',t['result_hash'],True,'s','o','operator')
    def test_budget_concurrency(self):
        self.mission([self.task(str(i)) for i in range(12)],attempt_budget=3)
        with ThreadPoolExecutor(max_workers=12) as pool: jobs=list(pool.map(lambda _:self.claim(),range(12)))
        self.assertEqual(sum(j is not None for j in jobs),3); self.assertEqual(self.k.missions()[0]['attempt_budget'],{'cap':3,'used':3})
    def test_budget_retry_charged(self):
        self.mission([self.task('a')],attempt_budget=1); self.claim(); self.now+=10; self.assertIsNone(self.claim()); self.assertEqual(self.k.missions()[0]['tasks'][0]['status'],'blocked')
    def test_worker_cannot_manage_evidence(self):
        with self.assertRaises(Forbidden): dispatch(self.k,'rakazo','cortex_add',dict(claim='x',source='x',parents=[],ttl_seconds=1))
    def test_invalid_evidence_atomic_submit(self):
        a=self.node(); self.c.revoke(a,'wrong','operator')
        with self.assertRaises(Conflict): self.mission([self.task('a',evidence_nodes=[a])],attempt_budget=1)
        self.assertEqual(self.k.missions(),[])
    def test_effectful_revocation_uncertain(self):
        a=self.node(); t=self.task('a',evidence_nodes=[a]); t.update(effect='send',target='specific recipient'); mid=self.mission([t]); task=self.k.missions()[0]['tasks'][0]; self.k.decide(mid,'a',task['spec_hash'],True,'operator'); self.claim(); self.c.revoke(a,'wrong','operator'); self.assertEqual(self.k.missions()[0]['tasks'][0]['status'],'uncertain')
    def test_frozen_qualification(self):
        from atlas.qualification import Qualification
        q=Qualification(self.k); cases=[dict(id=str(i),input=i,expected=i,critical=i==0) for i in range(20)]
        sid=q.freeze(cases,'operator')['suite']; self.assertEqual(sid,q.freeze(list(reversed(cases)),'operator')['suite']); cases[0]['input']='changed'; self.assertNotEqual(sid,q.freeze(cases,'operator')['suite'])
        good={str(i):i for i in range(20)}; bad={str(i):-1 for i in range(20)}
        result=q.run(sid,'base','candidate',bad,good,'operator'); self.assertTrue(result['eligible_for_operator_review']); self.assertFalse(result['automatically_deployed'])
        self.assertEqual(result['run'],q.run(sid,'base','candidate',bad,good,'operator')['run'])
        good['0']=False; self.assertFalse(q.run(sid,'base','candidate',bad,good,'operator')['eligible_for_operator_review'])
        del good['1']
        with self.assertRaises(ValueError): q.run(sid,'base','candidate',bad,good,'operator')
    def test_worker_cannot_qualify(self):
        with self.assertRaises(Forbidden): dispatch(self.k,'rakazo','qualification_freeze',{'cases':[]})
