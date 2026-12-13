import unittest
from atlas.adaptive_proposer import AdaptiveProposer
from atlas.core import canonical
from atlas.experiments import transform
class AdaptiveProposerTests(unittest.TestCase):
    def test_reflection_selects_nonhardcoded_operation(self):
        p=AdaptiveProposer()
        result=p({"program":canonical(["identity"])},{"program":[{"input":"z a","expected":"a z"},{"input":"b a","expected":"a b"}]},["program"])
        import json
        self.assertEqual(transform("z a",json.loads(result["program"])),"a z")
        self.assertGreater(p.evaluations,0)
        self.assertLessEqual(p.evaluations,72)
    def test_empty_reflection(self):
        p=AdaptiveProposer();c={"program":canonical(["identity"])}
        self.assertEqual(p(c,{"program":[]},["program"]),c)
        self.assertEqual(p.evaluations,0)
