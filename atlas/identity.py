"""Mission-scoped bearer identities; trusted operator provisions and revokes."""
import secrets
from .core import digest, identifier, Forbidden, Conflict, Missing, ROUTES

class Identities:
    def __init__(self,k): self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS workload_identity(id TEXT PRIMARY KEY, token_hash TEXT UNIQUE NOT NULL, backend TEXT NOT NULL, mission TEXT NOT NULL REFERENCES mission(id), expires REAL NOT NULL, revoked INTEGER NOT NULL DEFAULT 0)")
        db.execute("CREATE TABLE IF NOT EXISTS workload_lease(mission TEXT NOT NULL, task TEXT NOT NULL, principal TEXT NOT NULL REFERENCES workload_identity(id), lease TEXT NOT NULL, PRIMARY KEY(mission,task), FOREIGN KEY(mission,task) REFERENCES task(mission,id))")
    def issue(self,principal,backend,mission,ttl,actor):
        if actor!="operator": raise Forbidden("operator only")
        identifier(principal)
        if backend not in ROUTES.values() or type(ttl) is not int or not 60<=ttl<=86400: raise ValueError("invalid identity scope")
        token="atlas_w_"+secrets.token_urlsafe(32)
        with self.k.tx() as db:
            self.install(db)
            if not db.execute("SELECT 1 FROM mission WHERE id=?",(mission,)).fetchone(): raise Missing("mission absent")
            if db.execute("SELECT 1 FROM workload_identity WHERE id=?",(principal,)).fetchone(): raise Conflict("identity already exists")
            if db.execute("SELECT 1 FROM task WHERE mission=? AND backend=? AND status='running'",(mission,backend)).fetchone(): raise Conflict("drain existing leases before enabling scoped identity")
            db.execute("INSERT INTO workload_identity VALUES(?,?,?,?,?,0)",(principal,digest(token),backend,mission,self.k.clock()+ttl))
            self.k.event(db,actor,"identity.issued",{"principal":principal,"backend":backend,"mission":mission})
        return token
    def authenticate(self,token):
        if not isinstance(token,str) or not token.startswith("atlas_w_"): raise Forbidden("invalid identity")
        with self.k.tx() as db:
            self.install(db)
            r=db.execute("SELECT * FROM workload_identity WHERE token_hash=?",(digest(token),)).fetchone()
            if not r: raise Forbidden("unknown identity")
            self.check(db,r["id"],r["backend"],r["mission"])
            return {"principal":r["id"],"backend":r["backend"],"mission":r["mission"]}
    def check(self,db,principal,backend,mission):
        r=db.execute("SELECT * FROM workload_identity WHERE id=?",(principal,)).fetchone()
        if not r or r["revoked"] or r["expires"]<=self.k.clock() or r["backend"]!=backend or r["mission"]!=mission:
            raise Forbidden("identity expired, revoked or out of scope")
    def protected(self,db,mission,backend):
        return bool(db.execute("SELECT 1 FROM workload_identity WHERE mission=? AND backend=?",(mission,backend)).fetchone())
    def revoke(self,principal,actor):
        if actor!="operator": raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db)
            row=db.execute("SELECT revoked FROM workload_identity WHERE id=?",(principal,)).fetchone()
            if not row: raise Missing("identity absent")
            if not row[0]:
                db.execute("UPDATE workload_identity SET revoked=1 WHERE id=?",(principal,))
                db.execute("UPDATE task SET expiry=? WHERE status='running' AND EXISTS(SELECT 1 FROM workload_lease w WHERE w.mission=task.mission AND w.task=task.id AND w.principal=?)",(self.k.clock(),principal))
                self.k.event(db,actor,"identity.revoked",{"principal":principal})
                self.k._reconcile(db)
        return {"revoked":True}
    def dispatch(self,token,name,args):
        if not isinstance(args,dict): raise ValueError("object required")
        scope=self.authenticate(token); p=scope["principal"]; b=scope["backend"]; m=scope["mission"]
        if name=="compiled_execute":
            from .compiled_execution import CompiledExecution
            if set(args)!={"mission","task","lease"}:raise ValueError("invalid compiled execution arguments")
            return CompiledExecution(self.k).execute(token,**args)
        if name=="qualified_execute":
            from .qualified_execution import QualifiedExecution
            if set(args)!={"mission","task","lease"}:raise ValueError("invalid qualified execution arguments")
            return QualifiedExecution(self.k).execute(token,**args)
        if name in ("effect_reserve","effect_receipt"):
            from .handoff import Handoff
            required={"mission","task","lease","request_hash"} if name=="effect_reserve" else {"handoff","lease","provider_ref","observation"}
            if set(args)!=required: raise ValueError("invalid handoff arguments")
            return (Handoff(self.k).reserve if name=="effect_reserve" else Handoff(self.k).receipt)(token,**args)
        if name=="claim_task":
            if set(args)-{"seconds","local_inference"}: raise ValueError("unexpected argument")
            return self.k.claim(b,b,args.get("seconds",300),args.get("local_inference",False),principal=p,mission_scope=m)
        if name not in ("renew_lease","complete_task","inference_dispatch"): raise Forbidden("workload operation denied")
        if args.get("mission")!=m: raise Forbidden("mission scope mismatch")
        base={"mission","task","lease"}
        required=base if name in ("renew_lease","inference_dispatch") else base|{"success","summary","evidence"}
        if not required<=set(args) or set(args)- (required|({"seconds"} if name=="renew_lease" else set())): raise ValueError("invalid arguments")
        if name=="inference_dispatch":
            from .meter import Meter
            return Meter(self.k).authorize_dispatch(m,args["task"],args["lease"],b,p)
        if name=="renew_lease": return self.k.renew(m,args["task"],args["lease"],b,args.get("seconds",300),principal=p)
        return self.k.finish(m,args["task"],args["lease"],b,args["success"],args["evidence"],args["summary"],principal=p)
