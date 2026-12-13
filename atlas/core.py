"""Single-workspace durable mission kernel. No external actions are executed here."""
import contextlib
import hashlib
import json
import re
import secrets
import sqlite3
import time
import threading
from pathlib import Path

ROUTES = {"engineering": "infinitary", "research": "rakazo", "operations": "rakazo", "review": "infinitary"}
EFFECTS = {"read", "change", "send", "spend", "merge", "delete"}
TERMINAL = {"done", "failed", "denied", "blocked", "uncertain"}
IDENT = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$")

class Conflict(ValueError): pass
class Missing(ValueError): pass
class Forbidden(ValueError): pass

def canonical(x): return json.dumps(x, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
def digest(x): return hashlib.sha256(canonical(x).encode()).hexdigest()
def require_text(x, name, limit=16000):
    if not isinstance(x,str) or not x.strip() or len(x)>limit: raise ValueError(f"invalid {name}")
    return x.strip()
def identifier(x):
    if not isinstance(x,str) or not IDENT.fullmatch(x): raise ValueError("invalid identifier")
    return x

def normalize(spec):
    if not isinstance(spec,dict) or set(spec)-{"goal","tasks","attempt_budget"}: raise ValueError("invalid mission fields")
    goal=require_text(spec.get("goal"),"goal",4000); tasks=spec.get("tasks")
    if not isinstance(tasks,list) or not 1<=len(tasks)<=32: raise ValueError("1–32 tasks required")
    out=[]; ids=set()
    for t in tasks:
        if not isinstance(t,dict) or set(t)-{"id","title","instruction","kind","effect","depends_on","target","verify","local_inference","evidence_nodes"}: raise ValueError("invalid task fields")
        key=identifier(t.get("id")); kind=t.get("kind"); effect=t.get("effect")
        if key in ids or not isinstance(kind,str) or not isinstance(effect,str) or kind not in ROUTES or effect not in EFFECTS: raise ValueError("duplicate id or unknown kind/effect")
        ids.add(key); deps=t.get("depends_on",[])
        if not isinstance(deps,list) or len(deps)>32 or any(not isinstance(d,str) for d in deps) or len(set(deps))!=len(deps): raise ValueError("invalid dependencies")
        target=t.get("target", "")
        if effect!="read": target=require_text(target,"exact target",2000)
        elif target: target=require_text(target,"target",2000)
        elif not isinstance(target,str): raise ValueError("invalid target")
        verify=t.get("verify",False); local=t.get("local_inference",False)
        if not isinstance(verify,bool) or not isinstance(local,bool): raise ValueError("verification and inference flags must be boolean")
        if local and (kind!="research" or effect!="read" or not verify): raise ValueError("local inference requires verified read-only research")
        extra={k:t[k] for k in ("verify","local_inference") if k in t}
        if "evidence_nodes" in t:
            nodes=t["evidence_nodes"]
            if not isinstance(nodes,list) or len(nodes)>32 or any(not isinstance(n,str) or not re.fullmatch(r"[0-9a-f]{64}",n) for n in nodes) or len(set(nodes))!=len(nodes): raise ValueError("invalid evidence nodes")
            extra["evidence_nodes"]=sorted(nodes)
        out.append(dict(**extra,id=key,title=require_text(t.get("title"),"title",200),instruction=require_text(t.get("instruction"),"instruction"),kind=kind,effect=effect,depends_on=sorted(deps),target=target))
    # Kahn validation before persistence; order normalized for idempotency.
    done=set()
    while len(done)<len(out):
        ready={t["id"] for t in out if set(t["depends_on"])<=done and t["id"] not in done}
        if not ready: raise ValueError("dependency cycle or missing dependency")
        done.update(ready)
    # Inherit evidence requirements from every upstream task, even completed ones.
    by_id={t["id"]:t for t in out}
    for t in out:
        pending=list(t["depends_on"]); visited=set(); nodes=set(t.get("evidence_nodes",[]))
        while pending:
            d=pending.pop()
            if d in visited: continue
            visited.add(d); parent=by_id[d]; nodes.update(parent.get("evidence_nodes",[])); pending.extend(parent["depends_on"])
        if nodes: t["evidence_nodes"]=sorted(nodes)
    result={"goal":goal,"tasks":sorted(out,key=lambda t:t["id"])}
    if "attempt_budget" in spec:
        budget=spec["attempt_budget"]
        if type(budget) is not int or not 1<=budget<=96: raise ValueError("invalid attempt budget")
        result["attempt_budget"]=budget
    return result

SCHEMA='''
CREATE TABLE IF NOT EXISTS mission(id TEXT PRIMARY KEY, idem TEXT UNIQUE NOT NULL, hash TEXT NOT NULL, goal TEXT NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS task(mission TEXT NOT NULL REFERENCES mission(id), id TEXT NOT NULL, spec TEXT NOT NULL, hash TEXT NOT NULL, backend TEXT NOT NULL, status TEXT NOT NULL, attempt INTEGER NOT NULL DEFAULT 0, lease TEXT, expiry REAL, result TEXT, PRIMARY KEY(mission,id));
CREATE TABLE IF NOT EXISTS event(seq INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, actor TEXT NOT NULL, kind TEXT NOT NULL, payload TEXT NOT NULL, prev TEXT NOT NULL, hash TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS mission_budget(mission TEXT PRIMARY KEY REFERENCES mission(id), cap INTEGER NOT NULL, used INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS fact(id TEXT PRIMARY KEY, subject TEXT NOT NULL, predicate TEXT NOT NULL, value TEXT NOT NULL, source TEXT NOT NULL, recorded REAL NOT NULL, valid_from REAL NOT NULL, supersedes TEXT REFERENCES fact(id));
'''

_WRITER_LOCKS={}
_WRITER_LOCKS_GUARD=threading.Lock()

def writer_lock(path):
    key=str(Path(path).resolve())
    with _WRITER_LOCKS_GUARD:
        return _WRITER_LOCKS.setdefault(key,threading.RLock())

class Kernel:
    def __init__(self,path,clock=time.time):
        self.path=str(path); self.clock=clock
        Path(path).parent.mkdir(parents=True,exist_ok=True)
        with self.tx() as db:
            for statement in SCHEMA.split(";"):
                if statement.strip():db.execute(statement)
            db.execute("CREATE INDEX IF NOT EXISTS task_status_backend ON task(status,backend,mission,id)")
            db.execute("CREATE INDEX IF NOT EXISTS task_expiry ON task(status,expiry)")
            db.execute("CREATE INDEX IF NOT EXISTS mission_created ON mission(created,id)")
    @contextlib.contextmanager
    def tx(self):
        # SQLite allows one writer. Serialize same-process writers fairly enough
        # to avoid continuous lock reacquisition starving other worker threads.
        # Cross-process contention is bounded by SQLite's busy timeout.
        with writer_lock(self.path):
            db=sqlite3.connect(self.path,timeout=60,isolation_level=None); db.row_factory=sqlite3.Row
            try:
                db.execute("PRAGMA busy_timeout=60000")
                db.execute("PRAGMA foreign_keys=ON")
                if db.execute("PRAGMA journal_mode").fetchone()[0].lower()!="wal":
                    db.execute("PRAGMA journal_mode=WAL")
                db.execute("PRAGMA synchronous=FULL")
                db.execute("BEGIN IMMEDIATE")
                yield db
                if db.in_transaction: db.commit()
            except BaseException:
                if db.in_transaction: db.rollback()
                raise
            finally: db.close()
    def event(self,db,actor,kind,payload):
        prev=db.execute("SELECT hash FROM event ORDER BY seq DESC LIMIT 1").fetchone(); prev=prev[0] if prev else "0"*64
        ts=float(self.clock()); data=dict(ts=ts,actor=actor,kind=kind,payload=payload,prev=prev)
        db.execute("INSERT INTO event(ts,actor,kind,payload,prev,hash) VALUES(?,?,?,?,?,?)",(ts,actor,kind,canonical(payload),prev,digest(data)))
    def task(self,db,mission,task):
        r=db.execute("SELECT * FROM task WHERE mission=? AND id=?",(mission,task)).fetchone()
        if not r: raise Missing("task not found")
        return r
    def submit(self,spec,idem,actor):
        with self.tx() as db:
            return self._submit(db,spec,idem,actor)
    def _submit(self,db,spec,idem,actor):
        idem=require_text(idem,"idempotency key",128); spec=normalize(spec); h=digest(spec)
        old=db.execute("SELECT id,hash FROM mission WHERE idem=?",(idem,)).fetchone()
        if old:
            if old["hash"]!=h: raise Conflict("idempotency key already used for different mission")
            return {"id":old["id"],"replayed":True}
        mid=secrets.token_hex(12)
        db.execute("INSERT INTO mission VALUES(?,?,?,?,?)",(mid,idem,h,spec["goal"],self.clock()))
        if "attempt_budget" in spec: db.execute("INSERT INTO mission_budget(mission,cap) VALUES(?,?)",(mid,spec["attempt_budget"]))
        from .cortex import Cortex
        cortex=Cortex(self); cortex.install(db)
        for t in spec["tasks"]:
            for node in t.get("evidence_nodes",[]):
                if not cortex.check(db,node,self.clock())["usable"]: raise Conflict("unusable evidence")
            db.execute("INSERT INTO task(mission,id,spec,hash,backend,status) VALUES(?,?,?,?,?,?)",(mid,t["id"],canonical(t),digest(t),ROUTES[t["kind"]],"queued" if t["effect"]=="read" else "approval"))
        self.event(db,actor,"mission.created",{"id":mid,"spec_hash":h,"task_count":len(spec["tasks"])})
        return {"id":mid,"replayed":False}
    def decide(self,mid,tid,expected_hash,allow,actor):
        if actor!="operator": raise Forbidden("operator only")
        if not isinstance(allow,bool): raise ValueError("allow must be boolean")
        with self.tx() as db:
            t=self.task(db,mid,tid)
            if t["status"]!="approval" or t["hash"]!=expected_hash: raise Conflict("stale or invalid approval")
            db.execute("UPDATE task SET status=? WHERE mission=? AND id=?",("queued" if allow else "denied",mid,tid))
            self.event(db,actor,"task.approved" if allow else "task.denied",{"mission":mid,"task":tid,"spec_hash":expected_hash})
            self._reconcile(db)
    def _reconcile(self,db):
        now=self.clock()
        expired=db.execute("SELECT * FROM task WHERE status='running' AND expiry<=?",(now,)).fetchall()
        from .evolution import Evolution, decision
        active=Evolution(self).active(db) if expired else None
        policy=active["policy"] if active else None
        from .cortex import Cortex
        cortex=Cortex(self); cortex.install(db)
        for t in expired:
            # Never automatically reissue a potentially effectful operation after ambiguous failure.
            s=json.loads(t["spec"]); evidence_valid=all(cortex.check(db,n,now)["usable"] for n in s.get("evidence_nodes",[]))
            status=decision(policy,s["effect"],t["attempt"],evidence_valid)
            db.execute("UPDATE task SET status=?,lease=NULL,expiry=NULL WHERE mission=? AND id=?",(status,t["mission"],t["id"]))
            self.event(db,"kernel","lease.expired",{"mission":t["mission"],"task":t["id"],"status":status,"attempt":t["attempt"],"effect":s["effect"],"evidence_valid":evidence_valid,"policy_id":active["id"],"policy_generation":active["generation"]})
        for t in db.execute("SELECT * FROM task WHERE status IN ('queued','approval','running','verification') AND json_array_length(json_extract(spec,'$.evidence_nodes'))>0").fetchall():
            spec=json.loads(t["spec"])
            if any(not cortex.check(db,n,now)["usable"] for n in spec.get("evidence_nodes",[])):
                status="uncertain" if t["status"] in ("running","verification") and spec["effect"]!="read" else "blocked"
                db.execute("UPDATE task SET status=?,lease=NULL,expiry=NULL WHERE mission=? AND id=?",(status,t["mission"],t["id"]))
                self.event(db,"kernel","task.evidence_invalidated",{"mission":t["mission"],"task":t["id"],"status":status})
        while True:
            changed=False
            for t in db.execute("SELECT * FROM task WHERE status IN ('queued','approval') AND json_array_length(json_extract(spec,'$.depends_on'))>0").fetchall():
                deps=json.loads(t["spec"])["depends_on"]
                if any(self.task(db,t["mission"],d)["status"] in TERMINAL-{"done"} for d in deps):
                    db.execute("UPDATE task SET status='blocked' WHERE mission=? AND id=?",(t["mission"],t["id"]))
                    self.event(db,"kernel","task.blocked",{"mission":t["mission"],"task":t["id"]}); changed=True
            if not changed: break
    def claim(self,backend,actor,seconds=300,local_inference=False,*,principal=None,mission_scope=None):
        if not isinstance(local_inference,bool): raise ValueError("invalid worker mode")
        if actor!=backend or backend not in ROUTES.values(): raise Forbidden("backend identity mismatch")
        if principal is not None: identifier(principal)
        if not isinstance(seconds,int) or isinstance(seconds,bool) or not 10<=seconds<=3600: raise ValueError("lease must be 10–3600 seconds")
        with self.tx() as db:
            self._reconcile(db)
            from .identity import Identities
            identities=Identities(self); identities.install(db)
            if principal is not None: identities.check(db,principal,backend,mission_scope)
            from .workspace_budget import WorkspaceBudget
            workspace_budget=WorkspaceBudget(self)
            if not workspace_budget.available(db):return None
            for t in db.execute("SELECT t.* FROM task t JOIN mission m ON t.mission=m.id WHERE t.status='queued' AND t.backend=? ORDER BY m.created,t.id",(backend,)).fetchall():
                t=self.task(db,t["mission"],t["id"])
                if t["status"]!="queued": continue
                from .stress_capital import StressCapital
                if not StressCapital(self).allows(db,t["mission"]):continue
                from .circuit_breaker import CircuitBreaker
                if CircuitBreaker(self).blocked(db,t["mission"]):continue
                from .economy import Economy
                from .institution import Institution
                try:
                    Economy(self).guard(db,t["mission"])
                    Institution(self).guard(db,t["mission"])
                    from .qualification_lock import QualificationLock
                    QualificationLock(self).guard(db,t["mission"])
                    from .compiled_execution import CompiledExecution
                    compiled=CompiledExecution(self)
                    if compiled.bound(db,t["mission"],t["id"]):
                        if principal is None:continue
                        compiled.guard(db,t)
                    from .dependency_fence import guard_ancestors
                    guard_ancestors(self,db,t)
                except (Conflict,Missing,Forbidden): continue
                if principal is not None and t["mission"]!=mission_scope: continue
                if principal is None and identities.protected(db,t["mission"],backend): continue
                spec=json.loads(t["spec"]);
                from .effect_policy import EffectPolicy
                if not EffectPolicy(self).guard_claim(db,t["mission"],spec,principal): continue
                if spec.get("local_inference",False)!=local_inference: continue
                from .opa_runtime import claim_allowed
                if not claim_allowed(spec,backend,t["attempt"]+1): continue
                deps=[self.task(db,t["mission"],d) for d in spec["depends_on"]]
                if any(d["status"]!="done" for d in deps): continue
                budget=db.execute("SELECT cap,used FROM mission_budget WHERE mission=?",(t["mission"],)).fetchone()
                if budget and budget["used"]>=budget["cap"]:
                    db.execute("UPDATE task SET status='blocked' WHERE mission=? AND id=?",(t["mission"],t["id"]))
                    self.event(db,"kernel","task.budget_exhausted",{"mission":t["mission"],"task":t["id"]}); self._reconcile(db); continue
                from .meter import Meter
                inference_cap=Meter(self).configured(db,t["mission"]) if local_inference else None
                if local_inference and principal is not None and not inference_cap: continue
                if inference_cap:
                    if not Meter(self).admit(db,t["mission"],t["id"],t["attempt"]+1):
                        db.execute("UPDATE task SET status='blocked' WHERE mission=? AND id=?",(t["mission"],t["id"]))
                        self.event(db,"kernel","task.inference_budget_exhausted",{"mission":t["mission"],"task":t["id"]}); self._reconcile(db); continue
                if budget: db.execute("UPDATE mission_budget SET used=used+1 WHERE mission=?",(t["mission"],))
                workspace_budget.charge(db)
                lease=secrets.token_urlsafe(32); attempt=t["attempt"]+1; expiry=self.clock()+seconds
                db.execute("UPDATE task SET status='running',attempt=?,lease=?,expiry=? WHERE mission=? AND id=?",(attempt,digest(lease),expiry,t["mission"],t["id"]))
                db.execute("DELETE FROM workload_lease WHERE mission=? AND task=?",(t["mission"],t["id"]))
                if principal is not None: db.execute("INSERT INTO workload_lease VALUES(?,?,?,?)",(t["mission"],t["id"],principal,digest(lease)))
                self.event(db,principal or actor,"task.claimed",{"mission":t["mission"],"task":t["id"],"attempt":attempt,"spec_hash":t["hash"]})
                return dict(mission=t["mission"],goal=db.execute("SELECT goal FROM mission WHERE id=?",(t["mission"],)).fetchone()[0],task=spec,spec_hash=t["hash"],lease=lease,expires=expiry,attempt=attempt,inference_metered=bool(inference_cap),dependencies=[{"task":d["id"],"result":json.loads(d["result"])} for d in deps])
            return None
    def _held(self,db,mid,tid,lease,actor,principal=None):
        t=self.task(db,mid,tid)
        from .circuit_breaker import CircuitBreaker
        if CircuitBreaker(self).blocked(db,mid):raise Conflict("mission circuit open")
        from .economy import Economy
        Economy(self).guard(db,mid)
        from .institution import Institution
        Institution(self).guard(db,mid)
        from .qualification_lock import QualificationLock
        QualificationLock(self).guard(db,mid)
        from .compiled_execution import CompiledExecution
        CompiledExecution(self).guard(db,t)
        from .dependency_fence import guard_ancestors
        guard_ancestors(self,db,t)
        if t["backend"]!=actor: raise Forbidden("backend identity mismatch")
        if not isinstance(lease,str) or t["status"]!="running" or t["expiry"]<=self.clock() or not secrets.compare_digest(t["lease"],digest(lease)): raise Conflict("lease expired, replaced or invalid")
        from .identity import Identities
        identities=Identities(self); identities.install(db)
        bound=db.execute("SELECT principal,lease FROM workload_lease WHERE mission=? AND task=?",(mid,tid)).fetchone()
        if bound and (principal!=bound["principal"] or bound["lease"]!=digest(lease)): raise Forbidden("workload lease mismatch")
        if principal is not None:
            identities.check(db,principal,actor,mid)
            if not bound: raise Forbidden("unbound workload lease")
        from .cortex import Cortex
        cortex=Cortex(self); cortex.install(db)
        if any(not cortex.check(db,n,self.clock())["usable"] for n in json.loads(t["spec"]).get("evidence_nodes",[])): raise Conflict("evidence invalidated")
        return t
    def renew(self,mid,tid,lease,actor,seconds=300,*,principal=None):
        if not isinstance(seconds,int) or isinstance(seconds,bool) or not 10<=seconds<=3600: raise ValueError("invalid lease duration")
        with self.tx() as db:
            self._held(db,mid,tid,lease,actor,principal); expiry=self.clock()+seconds
            db.execute("UPDATE task SET expiry=? WHERE mission=? AND id=?",(expiry,mid,tid)); self.event(db,principal or actor,"lease.renewed",{"mission":mid,"task":tid,"expiry":expiry}); return {"expires":expiry}
    def finish(self,mid,tid,lease,actor,success,evidence,summary,*,principal=None):
        if not isinstance(success,bool): raise ValueError("success must be boolean")
        summary=require_text(summary,"summary",20000)
        if not isinstance(evidence,list) or len(evidence)>20 or (success and not evidence): raise ValueError("successful work requires 1–20 evidence receipts")
        receipts=[]
        for e in evidence:
            if not isinstance(e,dict) or set(e)!={"source","observation"}: raise ValueError("receipt requires source and observation")
            item={"source":require_text(e["source"],"source",2000),"observation":require_text(e["observation"],"observation",12000)}
            receipts.append({**item,"receipt_hash":digest(item),"verification":"worker-reported"})
        result=dict(summary=summary,evidence=receipts,success=success)
        with self.tx() as db:
            t=self._held(db,mid,tid,lease,actor,principal)
            if success:
                from .qualified_execution import QualifiedExecution
                if QualifiedExecution(self).bound(db,mid,tid):raise Conflict("use qualified execution path")
                from .compiled_execution import CompiledExecution
                if CompiledExecution(self).bound(db,mid,tid):raise Conflict("use compiled execution path")
                from .effect_policy import EffectPolicy
                EffectPolicy(self).guard_completion(db,t,principal)
            status=("verification" if json.loads(t["spec"]).get("verify") else "done") if success else ("failed" if json.loads(t["spec"])["effect"]=="read" else "uncertain")
            db.execute("UPDATE task SET status=?,result=?,lease=NULL,expiry=NULL WHERE mission=? AND id=?",(status,canonical(result),mid,tid))
            self.event(db,principal or actor,"task.completed",{"mission":mid,"task":tid,"status":status,"result_hash":digest(result),"attempt":t["attempt"]})
            self._reconcile(db); return {"status":status}
    def verify_result(self,mid,tid,result_hash,accept,source,observation,actor):
        if actor!="operator": raise Forbidden("operator only")
        if not isinstance(accept,bool): raise ValueError("accept must be boolean")
        evidence={"source":require_text(source,"source",2000),"observation":require_text(observation,"observation",12000)}
        with self.tx() as db:
            t=self.task(db,mid,tid)
            from .circuit_breaker import CircuitBreaker
            if CircuitBreaker(self).blocked(db,mid):raise Conflict("mission circuit open")
            from .economy import Economy
            Economy(self).guard(db,mid)
            from .institution import Institution
            Institution(self).guard(db,mid)
            from .qualification_lock import QualificationLock
            QualificationLock(self).guard(db,mid)
            from .cortex import Cortex
            cortex=Cortex(self); cortex.install(db)
            if any(not cortex.check(db,n,self.clock())["usable"] for n in json.loads(t["spec"]).get("evidence_nodes",[])): raise Conflict("evidence invalidated")
            if t["status"]!="verification" or not t["result"]: raise Conflict("not awaiting verification")
            result=json.loads(t["result"])
            if digest(result)!=result_hash: raise Conflict("stale result hash")
            if accept:
                from .qualified_execution import QualifiedExecution
                QualifiedExecution(self).verify_bound_result(db,t,result)
                from .compiled_execution import CompiledExecution
                CompiledExecution(self).verify(db,t,result)
                from .dependency_fence import guard_ancestors
                guard_ancestors(self,db,t)
                from .execution_witness import ExecutionWitness
                ExecutionWitness(self).guard(db,t,result_hash)
            status="done" if accept else "failed"
            result["review"]={**evidence,"accepted":accept,"reviewed_hash":result_hash,"verification":"operator-attested"}
            db.execute("UPDATE task SET status=?,result=? WHERE mission=? AND id=?",(status,canonical(result),mid,tid))
            self.event(db,actor,"task.verified",{"mission":mid,"task":tid,"status":status,"reviewed_hash":result_hash,"result_hash":digest(result)})
            self._reconcile(db)
            return {"status":status}
    def reconcile_uncertain(self,mid,tid,expected_hash,occurred,source,observation,actor):
        """Resolve only with operator-provided independent observation; never silently retry."""
        if actor!="operator": raise Forbidden("operator only")
        if not isinstance(occurred,bool): raise ValueError("occurred must be boolean")
        evidence={"source":require_text(source,"source",2000),"observation":require_text(observation,"observation",12000)}
        with self.tx() as db:
            self._reconcile(db); t=self.task(db,mid,tid)
            if t["status"]!="uncertain" or t["hash"]!=expected_hash: raise Conflict("stale or invalid reconciliation")
            # Dependents were blocked on ambiguous outcome; deliberately do not revive them.
            status="done" if occurred else "failed"
            receipt={**evidence,"receipt_hash":digest(evidence),"verification":"operator-reported"}
            prior=json.loads(t["result"]) if t["result"] else None
            result={"summary":"Operator reconciled ambiguous effect; dependents remain blocked","success":occurred,"evidence":[receipt],"prior_report":prior}
            db.execute("UPDATE task SET status=?,result=? WHERE mission=? AND id=?",(status,canonical(result),mid,tid))
            self.event(db,actor,"task.reconciled",{"mission":mid,"task":tid,"status":status,"spec_hash":expected_hash,"result_hash":digest(result)})
            return {"status":status,"dependents_reopened":False}
    def missions(self):
        with self.tx() as db:
            self._reconcile(db)
            out=[]
            for m in db.execute("SELECT id,goal,created FROM mission ORDER BY created DESC LIMIT 100").fetchall():
                ts=[]
                for t in db.execute("SELECT * FROM task WHERE mission=? ORDER BY id",(m["id"],)):
                    spec=json.loads(t["spec"])
                    from .cortex import Cortex
                    checks=[Cortex(self).check(db,n,self.clock()) for n in spec.get("evidence_nodes",[])]
                    ts.append(dict(**spec,**({"evidence_usable":all(c["usable"] for c in checks)} if checks else {}),spec_hash=t["hash"],status=t["status"],backend=t["backend"],attempt=t["attempt"],result=json.loads(t["result"]) if t["result"] else None,result_hash=digest(json.loads(t["result"])) if t["result"] else None))
                budget=db.execute("SELECT cap,used FROM mission_budget WHERE mission=?",(m["id"],)).fetchone()
                out.append({**dict(m),"tasks":ts,**({"attempt_budget":dict(budget)} if budget else {})})
            return out
    def remember(self,subject,predicate,value,source,actor,valid_from=None):
        if actor!="operator": raise Forbidden("operator only; worker claims are not facts")
        subject=require_text(subject,"subject",300); predicate=require_text(predicate,"predicate",300); value=require_text(value,"value",10000); source=require_text(source,"source",2000)
        with self.tx() as db:
            now=self.clock(); when=now if valid_from is None else valid_from
            if not isinstance(when,(int,float)) or isinstance(when,bool) or not 0<=when<=now: raise ValueError("invalid valid_from")
            prev=db.execute("SELECT id,valid_from FROM fact WHERE subject=? AND predicate=? ORDER BY valid_from DESC, recorded DESC,rowid DESC LIMIT 1",(subject,predicate)).fetchone()
            if prev and when<prev["valid_from"]: raise Conflict("retroactive correction needs explicit migration")
            fid=secrets.token_hex(12); db.execute("INSERT INTO fact VALUES(?,?,?,?,?,?,?,?)",(fid,subject,predicate,value,source,now,when,prev["id"] if prev else None))
            self.event(db,actor,"memory.recorded",{"id":fid,"content_hash":digest([subject,predicate,value,source,when])}); return {"id":fid}
    def recall(self,query,as_of=None,known_at=None):
        q=require_text(query,"query",500).lower(); now=self.clock(); as_of=now if as_of is None else as_of; known_at=now if known_at is None else known_at
        if any(not isinstance(x,(int,float)) or isinstance(x,bool) or not 0<=x<=now for x in (as_of,known_at)): raise ValueError("invalid temporal cutoff")
        terms=set(re.findall(r"\w+",q)); out=[]; seen=set()
        with self.tx() as db:
            for row in db.execute("SELECT * FROM fact WHERE recorded<=? AND valid_from<=? ORDER BY valid_from DESC,recorded DESC,rowid DESC",(known_at,as_of)):
                f=dict(row); k=(f["subject"],f["predicate"])
                if k in seen: continue
                seen.add(k); hits=len(terms&set(re.findall(r"\w+",(f["subject"]+" "+f["predicate"]+" "+f["value"]).lower())))
                if hits: out.append({**f,"match_terms":hits,"trust":"operator-recorded"})
        return sorted(out,key=lambda f:(-f["match_terms"],-f["recorded"],f["id"]))[:20]
    def audit(self):
        with self.tx() as db:
            prev="0"*64; count=0
            for r in db.execute("SELECT * FROM event ORDER BY seq"):
                data=dict(ts=r["ts"],actor=r["actor"],kind=r["kind"],payload=json.loads(r["payload"]),prev=prev)
                if r["prev"]!=prev or digest(data)!=r["hash"]: return {"valid":False,"first_invalid":r["seq"]}
                prev=r["hash"]; count+=1
            return {"valid":True,"events":count,"head":prev}
    def events(self):
        with self.tx() as db:
            return [{**dict(r),"payload":json.loads(r["payload"])} for r in db.execute("SELECT * FROM event ORDER BY seq DESC LIMIT 100")]
