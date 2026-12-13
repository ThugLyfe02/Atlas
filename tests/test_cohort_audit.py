import tempfile
import unittest
from pathlib import Path
from atlas.core import Conflict
from atlas.cohort_audit import PrivateCohortLedger
class CohortAuditTests(unittest.TestCase):
    def test_cross_salt_and_normalized_overlap(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"audit.db";ledger=PrivateCohortLedger(path,b"x"*32)
            def cases(offset):
                return [dict(id="c"+str(i),input="PRIVATE "+str(i+offset),expected="fixture",critical=i==19) for i in range(20)]
            ledger.reserve(cases(0),"a"*64)
            with self.assertRaises(Conflict):ledger.reserve(cases(0),"b"*64)
            altered=cases(0)
            for c in altered:c["input"]="  "+c["input"].lower()+"  "
            with self.assertRaises(Conflict):ledger.reserve(altered,"c"*64)
            self.assertEqual(ledger.reserve(cases(100),"d"*64)["fingerprint_count"],40)
            with self.assertRaises(Conflict):PrivateCohortLedger(path,b"y"*32).reserve(cases(200),"e"*64)
            self.assertNotIn(b"PRIVATE",path.read_bytes())
