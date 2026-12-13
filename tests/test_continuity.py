import tempfile
import unittest
from pathlib import Path
from atlas.core import Kernel, Conflict, Forbidden
from atlas.continuity import anchor, verify_anchor, backup

class ContinuityTests(unittest.TestCase):
    def test_anchor_detects_truncation(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(Path(d)/"db")
            k.remember("a","b","c","fixture","operator")
            r=anchor(k,b"x"*32,"operator")
            k.remember("d","e","f","fixture","operator")
            self.assertTrue(verify_anchor(k,r,b"x"*32))
            with self.assertRaises(Conflict): verify_anchor(k,r,b"y"*32)
            with k.tx() as db: db.execute("DELETE FROM event")
            with self.assertRaises(Conflict): verify_anchor(k,r,b"x"*32)
    def test_backup_reopen(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(Path(d)/"db")
            k.remember("a","b","c","fixture","operator")
            dest=Path(d)/"copy"
            receipt=backup(k,dest,"operator")
            clone=Kernel(dest)
            self.assertEqual(clone.audit()["head"],receipt["journal_head"])
            self.assertEqual(clone.recall("a")[0]["value"],"c")
            with self.assertRaises(FileExistsError): backup(k,dest,"operator")
            with self.assertRaises(Forbidden): backup(k,Path(d)/"other","rakazo")
