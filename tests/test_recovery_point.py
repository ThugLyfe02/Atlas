import tempfile
import unittest
from pathlib import Path
from atlas.core import Kernel,Conflict
from atlas.continuity import anchor,backup
from atlas.recovery_point import assess

class RecoveryPointTests(unittest.TestCase):
    def test_old_backup_and_verified_prefix(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(Path(d)/"live")
            k.remember("a","b","c","fixture","operator")
            dest=Path(d)/"copy";backup(k,dest,"operator")
            k.remember("x","y","z","fixture","operator")
            a=anchor(k,b"x"*32,"operator")
            r=assess(Kernel(dest),a,b"x"*32,"operator")
            self.assertEqual(r["minimum_missing_event_count"],1)
            self.assertFalse(r["zero_acknowledged_journal_loss_proven"])
            self.assertTrue(assess(k,a,b"x"*32,"operator")["zero_acknowledged_journal_loss_proven"])
            self.assertFalse(assess(k,a,b"x"*32,"operator")["full_state_recovery_proven"])
            with self.assertRaises(Conflict):assess(k,a,b"y"*32,"operator")
