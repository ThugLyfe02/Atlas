import unittest
from atlas.model_proposer import ModelProposer
class ProposalTests(unittest.TestCase):
    def test_bounded_and_validated(self):
        calls=[]
        def transport(url,body,**kw):
            calls.append((url,body))
            return {"choices":[{"message":{"content":"[\"strip\",\"lower\"]"}}]}
        p=ModelProposer("http://127.0.0.1:1234/v1","fixture",1,transport)
        a={"program":"[\"identity\"]"}
        self.assertEqual(p(a,{},["program"]),{"program":"[\"strip\",\"lower\"]"})
        self.assertEqual(p(a,{},["program"]),a)
        self.assertEqual(len(calls),1)
        self.assertEqual(calls[0][1]["max_tokens"],64)
    def test_reject_nonlocal_and_invalid(self):
        with self.assertRaises(ValueError):ModelProposer("https://example.com","fixture")
        p=ModelProposer("http://127.0.0.1:1234","fixture",1,lambda *a,**kw:{"choices":[{"message":{"content":"[\"exec\"]"}}]})
        with self.assertRaises(ValueError):p({}, {}, ["program"])
