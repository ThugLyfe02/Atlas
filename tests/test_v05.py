import tempfile, unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from atlas.core import Kernel, Conflict, Forbidden
from atlas.lab import Lab
from atlas.resources import Resources
from atlas.cortex import Cortex
from atlas.interface import dispatch, allowed

class V05(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.now=1000; self.k=Kernel(Path(self.tmp.name)/'state.db',clock=lambda:self.now); self.lab=Lab(self.k); self.r=Resources(self.k)
        self.mid=self.k.submit({'goal':'test','tasks':[{'id':'a','title':'A','instruction':'test','kind':'research','effect':'read'}]},'key','operator')['id']
    def test_campaign(self):
        self.k.claim('rakazo','rakazo',10); self.now+=10; self.k.missions()
        report=self.lab.campaign('operator'); self.assertEqual(len(report['historical_cases']),1); self.assertEqual(len(report['candidates']),3)
        self.assertTrue(all(c['passed'] and c['qualification']['cases']==48 for c in report['candidates'])); self.assertFalse(report['automatic_activation']); self.assertFalse(report['performance_proven'])
        self.assertEqual(report,self.lab.campaign('operator')); self.assertEqual(report['baseline']['generation'],0)
    def test_tampered_journal(self):
        with self.k.tx() as db: db.execute("UPDATE event SET payload='{}'")
        with self.assertRaises(Conflict): self.lab.campaign('operator')
    def skill(self):
        c=Cortex(self.k); n=c.add('claim','source',[],10,'operator')['id']; return c,n,self.lab.register_skill('skill','instructions',[n],'operator')['id']
    def test_skill_expiry(self):
        c,n,s=self.skill(); self.assertEqual(self.lab.recall_skill(s,'operator')['instructions'],'instructions'); self.now+=10
        with self.assertRaises(Conflict): self.lab.recall_skill(s,'operator')
    def test_skill_revocation(self):
        c,n,s=self.skill(); c.revoke(n,'invalid','operator')
        with self.assertRaises(Conflict): self.lab.recall_skill(s,'operator')
    def test_skill_retirement(self):
        c,n,s=self.skill(); self.lab.retire_skill(s,'operator'); self.lab.retire_skill(s,'operator')
        with self.assertRaises(Conflict): self.lab.recall_skill(s,'operator')
    def test_skill_tampering(self):
        c,n,s=self.skill()
        with self.k.tx() as db: db.execute("UPDATE lab_skill SET body='{}'")
        with self.assertRaises(Conflict): self.lab.recall_skill(s,'operator')
    def test_calibration(self):
        self.assertIsNone(self.lab.calibration('m','operator')['brier'])
        self.lab.observe('a','m',0.8,True,'review','operator'); self.lab.observe('b','m',0.8,False,'review','operator')
        self.lab.observe('a','m',0.8,True,'review','operator'); report=self.lab.calibration('m','operator')
        self.assertEqual(report['count'],2); self.assertAlmostEqual(report['brier'],0.34); self.assertAlmostEqual(report['ece'],0.3)
        with self.assertRaises(Conflict): self.lab.observe('a','m',0.8,False,'review','operator')
        with self.assertRaises(ValueError): self.lab.observe('c','m',float('nan'),True,'review','operator')
    def test_resource_concurrency(self):
        self.r.configure(self.mid,30,'operator')
        def reserve(i):
            try: return self.r.reserve(self.mid,str(i),10,'operator')
            except Conflict: return None
        with ThreadPoolExecutor(max_workers=12) as pool: results=list(pool.map(reserve,range(12)))
        self.assertEqual(sum(r is not None for r in results),3); self.assertEqual(self.r.status(self.mid,'operator')['available'],0)
    def test_settlement(self):
        self.r.configure(self.mid,100,'operator'); rid=self.r.reserve(self.mid,'a',70,'operator')['id']
        with self.assertRaises(Conflict): self.r.settle(rid,71,'operator')
        self.assertEqual(self.r.status(self.mid,'operator')['held'],70); self.r.settle(rid,40,'operator'); self.r.settle(rid,40,'operator')
        self.assertEqual(self.r.status(self.mid,'operator'),{'cap':100,'held':0,'spent':40,'available':60})
        self.assertTrue(self.r.reserve(self.mid,'a',70,'operator')['replayed'])
        with self.assertRaises(Conflict): self.r.reserve(self.mid,'a',71,'operator')
        with self.assertRaises(Conflict): self.r.configure(self.mid,200,'operator')
    def test_operator_only(self):
        for name in ('lab_campaign','lab_register_skill','lab_recall_skill','lab_retire_skill','lab_observe','lab_calibration','resource_configure','resource_reserve','resource_settle','resource_status'):
            self.assertFalse(allowed(name,'rakazo'))
            with self.assertRaises(Forbidden): dispatch(self.k,'rakazo',name,{})
    def test_dispatch(self):
        self.assertEqual(len(dispatch(self.k,'operator','lab_campaign',{})['candidates']),3)
        dispatch(self.k,'operator','resource_configure',{'mission':self.mid,'cap':20}); self.assertEqual(dispatch(self.k,'operator','resource_status',{'mission':self.mid})['available'],20)
