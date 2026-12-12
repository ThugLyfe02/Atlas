"""Pure, deterministic model admission/ranking. Does not contact inference providers."""
from dataclasses import dataclass
from math import isfinite, sqrt, log

@dataclass(frozen=True)
class Model:
    id: str
    local: bool
    zdr_attested: bool  # supplied by an operator; NOT independent verification
    capabilities: frozenset[str]
    context_tokens: int
    estimated_cents: float
    p95_ms: float
    wins: int
    trials: int

def rank_models(models, required, sensitivity, tokens, max_cents, max_ms):
    if sensitivity not in {"restricted","confidential","public"}: raise ValueError("unknown sensitivity")
    if not isinstance(tokens,int) or isinstance(tokens,bool) or tokens<1 or not all(isfinite(x) and x>0 for x in (max_cents,max_ms)): raise ValueError("invalid constraints")
    accepted=[]; rejected=[]; ids=set(); required=set(required)
    for m in models:
        if not isinstance(m.id,str) or not m.id or m.id in ids or not isinstance(m.local,bool) or not isinstance(m.zdr_attested,bool): raise ValueError("invalid model identity/policy")
        ids.add(m.id)
        if not isinstance(m.trials,int) or not isinstance(m.wins,int) or not 0<=m.wins<=m.trials or not isinstance(m.context_tokens,int) or m.context_tokens<1 or not all(isfinite(x) and x>=0 for x in (m.estimated_cents,m.p95_ms)): raise ValueError("invalid observations")
        reasons=[]
        if sensitivity=="restricted" and not m.local: reasons.append("restricted data: local only")
        if sensitivity=="confidential" and not (m.local or m.zdr_attested): reasons.append("no operator-verified retention policy")
        if not required<=m.capabilities: reasons.append("missing capability")
        if tokens>m.context_tokens: reasons.append("context overflow")
        if m.estimated_cents>max_cents: reasons.append("estimated budget exceeded")
        if m.p95_ms>max_ms: reasons.append("latency budget exceeded")
        if reasons: rejected.append({"id":m.id,"reasons":reasons});continue
        # Wilson lower confidence bound; avoid selecting a high-variance winner on a handful of cases.
        n=m.trials; p=m.wins/n if n else 0.; z=1.96
        lower=(p+z*z/(2*n)-z*sqrt((p*(1-p)+z*z/(4*n))/n))/(1+z*z/n) if n else 0.
        score=lower-0.10*m.estimated_cents/max_cents-0.05*m.p95_ms/max_ms
        accepted.append({"id":m.id,"quality_lower_bound":lower,"score":score,"observations":n})
    accepted.sort(key=lambda x:(-x["score"],x["id"])); rejected.sort(key=lambda x:x["id"])
    return {"selected":accepted[0]["id"] if accepted else None,"eligible":accepted,"rejected":rejected,"abstained":not accepted,"note":"operator-supplied model registry and evaluation observations; no inference or ZDR guarantee"}
