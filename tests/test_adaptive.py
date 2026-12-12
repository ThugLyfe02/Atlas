import unittest
from atlas.adaptive import synthesize, competency, gaps, minimize_context, compare_shadow

class AdaptiveTests(unittest.TestCase):
    def test_workflow_read_only(self):
        stage=dict(id="r",title="Research",instruction="Review",kind="research")
        self.assertTrue(synthesize("goal",[stage],2)["tasks"][0]["verify"])
        with self.assertRaises(ValueError): synthesize("goal",[{**stage,"effect":"send"}],2)
    def test_competency_abstains(self):
        rows=[dict(agent="a",domain="math",correct=True)]
        self.assertFalse(competency(rows)[0]["qualified"])
        self.assertTrue(competency(rows*20)[0]["qualified"])
    def test_gap(self):
        self.assertEqual(gaps(["a","b","b"],["a"]),["b"])
    def test_context_scope(self):
        rows=[dict(id="a",value="allowed"),dict(id="b",value="secret")]
        self.assertEqual(minimize_context(rows,{"a"},100)["records"],rows[:1])
        self.assertEqual(minimize_context(rows,{"a"},0)["records"],[])
    def test_shadow_critical_gate(self):
        a={"x":dict(correct=True,critical=True),"y":dict(correct=False,critical=False)}
        b={"x":dict(correct=False,critical=True),"y":dict(correct=True,critical=False)}
        self.assertFalse(compare_shadow(a,b)["eligible_for_review"])
        with self.assertRaises(ValueError): compare_shadow(a,{"x":b["x"]})
