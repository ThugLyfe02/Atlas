"""Conservative exact claim grouping; conflicting claims remain distinct."""
import json
from collections import defaultdict
from .core import digest,Forbidden,Conflict
from .cortex import Cortex

def inspect(k,actor):
    if actor!="operator":raise Forbidden("operator only")
    with k.tx() as db:
        c=Cortex(k);c.install(db);groups=defaultdict(list)
        for r in db.execute("SELECT id,body FROM cortex_node ORDER BY id"):
            b=json.loads(r["body"])
            if digest(b)!=r["id"]:raise Conflict("evidence integrity")
            # Exact claim text only; never merge evidence, normalize meaning or count duplicates as independent.
            if c.check(db,r["id"],k.clock())["usable"]:
                groups[digest(b["claim"])].append(r["id"])
        duplicate=[{"claim_hash":h,"nodes":v,"redundant_count":len(v)-1} for h,v in sorted(groups.items()) if len(v)>1]
        body={"unique_exact_claims":len(groups),"duplicate_groups":duplicate,"redundant_nodes":sum(x["redundant_count"] for x in duplicate),"scope":"exact text grouping; no semantic equivalence or independent corroboration claim","mutated":False}
        return {"id":digest(body),**body}
