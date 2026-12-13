"""Durable external-effect handoff. No network execution; trusted adapters reconcile receipts."""
import json
from .core import canonical,digest,Conflict,Forbidden,Missing,require_text
from .identity import Identities

class Handoff:
    def __init__(self,k): self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS effect_handoff(id TEXT PRIMARY KEY, mission TEXT NOT NULL, task TEXT NOT NULL, attempt INTEGER NOT NULL, body TEXT NOT NULL, UNIQUE(mission,task), FOREIGN KEY(mission,task) REFERENCES task(mission,id))")
        db.execute("CREATE TABLE IF NOT EXISTS effect_receipt(id TEXT PRIMARY KEY REFERENCES effect_handoff(id), body TEXT NOT NULL, hash TEXT NOT NULL)")
    def reserve(self,token,mission,task,lease,request_hash):
        identity=Identities(self.k); s=identity.authenticate(token)
        if s["mission"]!=mission: raise Forbidden("scope mismatch")
        if not isinstance(request_hash,str) or len(request_hash)!=64 or any(c not in "0123456789abcdef" for c in request_hash): raise ValueError("request hash")
        with self.k.tx() as db:
            self.install(db)
            t=self.k._held(db,mission,task,lease,s["backend"],s["principal"])
            from .adapter_gateway import AdapterGateway
            AdapterGateway(self.k).guard(db,mission,s["principal"],s["backend"])
            spec=json.loads(t["spec"])
            if spec["effect"]=="read": raise Conflict("effect required")
            body=dict(mission=mission,task=task,attempt=t["attempt"],spec_hash=t["hash"],target=spec["target"],effect=spec["effect"],request_hash=request_hash,principal=s["principal"])
            key=digest(body)
            old=db.execute("SELECT id FROM effect_handoff WHERE mission=? AND task=?",(mission,task)).fetchone()
            if old:
                if old[0]!=key: raise Conflict("prior ambiguous handoff; never reissue")
                return {"id":key,"dispatch_permitted":False,"replayed":True}
            db.execute("INSERT INTO effect_handoff VALUES (?,?,?,?,?)",(key,mission,task,t["attempt"],canonical(body)))
            self.k.event(db,s["principal"],"effect.reserved",{"id":key,"mission":mission,"task":task})
            return {"id":key,"dispatch_permitted":True,"replayed":False}
    def receipt(self,token,handoff,lease,provider_ref,observation):
        identity=Identities(self.k);s=identity.authenticate(token)
        provider_ref=require_text(provider_ref,"provider reference",2000);observation=require_text(observation,"observation",12000)
        with self.k.tx() as db:
            self.install(db)
            r=db.execute("SELECT body FROM effect_handoff WHERE id=?",(handoff,)).fetchone()
            if not r: raise Missing("handoff absent")
            b=json.loads(r[0])
            if digest(b)!=handoff: raise Conflict("handoff integrity")
            if b["mission"]!=s["mission"] or b["principal"]!=s["principal"]: raise Forbidden("handoff scope")
            t=self.k._held(db,b["mission"],b["task"],lease,s["backend"],s["principal"])
            from .adapter_gateway import AdapterGateway
            AdapterGateway(self.k).guard(db,b["mission"],s["principal"],s["backend"])
            if t["attempt"]!=b["attempt"]: raise Conflict("attempt mismatch")
            body=dict(handoff=handoff,provider_ref=provider_ref,observation=observation,trust="worker-reported")
            h=digest(body)
            old=db.execute("SELECT hash FROM effect_receipt WHERE id=?",(handoff,)).fetchone()
            if old and old[0]!=h: raise Conflict("receipt immutable")
            if not old:
                db.execute("INSERT INTO effect_receipt VALUES (?,?,?)",(handoff,canonical(body),h))
                self.k.event(db,s["principal"],"effect.receipt",{"id":handoff,"hash":h})
            return {"hash":h,"independent_verification":False}
    def inventory(self,actor):
        if actor!="operator": raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db);out=[]
            for r in db.execute("SELECT h.id,h.body,t.status,o.body AS receipt,o.hash FROM effect_handoff h JOIN task t ON t.mission=h.mission AND t.id=h.task LEFT JOIN effect_receipt o ON o.id=h.id ORDER BY h.rowid DESC LIMIT 100"):
                b=json.loads(r["body"])
                if digest(b)!=r["id"]: raise Conflict("handoff integrity")
                receipt=json.loads(r["receipt"]) if r["receipt"] else None
                if receipt and (digest(receipt)!=r["hash"] or receipt["handoff"]!=r["id"]): raise Conflict("receipt integrity")
                out.append({"id":r["id"],**b,"status":r["status"],"receipt":receipt,"automatic_retry":False})
            return out
