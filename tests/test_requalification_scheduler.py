import tempfile
import unittest
from atlas.core import Kernel,Forbidden
from atlas.requalification_scheduler import RequalificationScheduler
class SchedulerTests(unittest.TestCase):
    def test_restart_and_schedule(self):
        with tempfile.TemporaryDirectory() as d:
            now=[1000.];k=Kernel(d+"/db",lambda:now[0]);s=RequalificationScheduler(k)
            self.assertEqual(s.tick("operator")["status"],"disabled")
            s.configure(True,60,"operator")
            self.assertEqual(s.tick("operator")["status"],"swept")
            s=RequalificationScheduler(Kernel(k.path,lambda:now[0]))
            self.assertEqual(s.tick("operator")["status"],"not_due")
            now[0]+=60
            self.assertEqual(s.tick("operator")["status"],"swept")
            s.configure(False,60,"operator")
            self.assertEqual(s.tick("operator")["status"],"disabled")
            with self.assertRaises(Forbidden):s.configure(True,60,"rakazo")
