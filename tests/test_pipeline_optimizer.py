import unittest
import itertools
from atlas.pipeline_optimizer import simplify,rewrite
from atlas.experiments import OPS,transform
from atlas.capability_compiler import CapabilityCompiler

class OptimizerTests(unittest.TestCase):
    def test_supported_rewrites_preserve_stage_behavior(self):
        samples=[""," x ","\t A\n B ","ß Σ İ","\u2003a\u2003","a\u0301","\x00  x  "]
        for n in range(1,4):
            for p in itertools.product(OPS,repeat=n):
                q=simplify(p)
                self.assertLessEqual(len(q),len(p))
                for x in samples:self.assertEqual(transform(x,p),transform(x,q),(p,x))
    def test_stage_boundaries_preserved(self):
        p=[["identity","strip","strip"],["identity"],["lower","identity"]]
        q=rewrite(p)
        self.assertEqual(q,[["strip"],["identity"],["lower"]])
        self.assertEqual(CapabilityCompiler.apply(p,"  ITEM  "),CapabilityCompiler.apply(q,"  ITEM  "))
