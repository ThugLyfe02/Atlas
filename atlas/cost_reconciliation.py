"""Immutable provider cost observations and conservative reservation reconciliation.

Separate local evaluator credentials attest invoice observations. No invoice
fetch, payment authority, currency conversion or provider authentication.
"""
import json
from .core import canonical,digest,identifier,require_text,Conflict,Forbidden,Missing
from .governance import Governance
from .resources import Resources

class CostReconciliation:
    def __init__(self,k):self.k=k
    def install(self,db):
        Resources(self.k).install(db)
        db.execute("CREATE TABLE IF NOT EXISTS cost_binding(reservation TEXT PRIMARY KEY REFERENCES resource_reservation(id),body TEXT NOT NULL,hash TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS cost_observation(id TEXT PRIMARY KEY,reservation TEXT UNIQUE NOT NULL REFERENCES cost_binding(reservation),provider TEXT NOT NULL,line_ref TEXT NOT NULL,body TEXT NOT NULL,UNIQUE(provider,line_ref))")
    def bind(self,reservation,provider,currency,actor):
        if actor!="operator":raise Forbidden("operator only")
        provider=identifier(provider)
        if not isinstance(currency,str) or len(currency)!=3 or not currency.isascii() or not currency.isalpha() or currency!=currency.upper():raise ValueError("currency code")
        with self.k.tx() as db:
            self.install(db)
            r=db.execute("SELECT * FROM resource_reservation WHERE id=?",(reservation,)).fetchone()
            if not r:raise Missing("reservation absent")
            if r["state"]!="held":raise Conflict("reservation no longer held")
            body={"reservation":reservation,"mission":r["mission"],"provider":provider,"currency":currency,"reserved_minor_units":r["amount"],"trust":"operator-declared monetary reservation"}
            key=digest(body)
            old=db.execute("SELECT hash FROM cost_binding WHERE reservation=?",(reservation,)).fetchone()
            if old and old[0]!=key:raise Conflict("cost binding immutable")
            # All monetary reservations for a mission must use the same currency.
            for row in db.execute("SELECT body,hash FROM cost_binding"):
                b=json.loads(row["body"])
                if digest(b)!=row["hash"]:raise Conflict("binding integrity")
                if b["mission"]==r["mission"] and b["currency"]!=currency:raise Conflict("mixed currency mission")
            if not old:
                db.execute("INSERT INTO cost_binding VALUES (?,?,?)",(reservation,canonical(body),key))
                self.k.event(db,actor,"cost.bound",{"reservation":reservation,"hash":key})
            return {"id":key,**body}
    def observe(self,token,reservation,line_ref,amount,evidence_hash):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="evaluator":raise Forbidden("evaluator credential required")
        line_ref=require_text(line_ref,"invoice line reference",512)
        if type(amount) is not int or not 0<=amount<=10**12:raise ValueError("minor unit amount")
        if not isinstance(evidence_hash,str) or len(evidence_hash)!=64 or any(x not in "0123456789abcdef" for x in evidence_hash):raise ValueError("evidence hash")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db)
            r=db.execute("SELECT body,hash FROM cost_binding WHERE reservation=?",(reservation,)).fetchone()
            if not r:raise Missing("binding absent")
            b=json.loads(r["body"])
            if digest(b)!=r["hash"] or b["reservation"]!=reservation:raise Conflict("binding integrity")
            body={"binding":r["hash"],"reservation":reservation,"provider":b["provider"],"currency":b["currency"],"line_ref":line_ref,"amount_minor_units":amount,"evidence_hash":evidence_hash,"reviewer":p,"trust":"credential-separated attestation; invoice not independently retrieved"}
            key=digest(body)
            old=db.execute("SELECT id FROM cost_observation WHERE reservation=?",(reservation,)).fetchone()
            if old:
                if old[0]!=key:raise Conflict("observation immutable")
                return {"id":key,**body,"replayed":True}
            if db.execute("SELECT 1 FROM cost_observation WHERE provider=? AND line_ref=?",(b["provider"],line_ref)).fetchone():raise Conflict("invoice line already allocated")
            db.execute("INSERT INTO cost_observation VALUES (?,?,?,?,?)",(key,reservation,b["provider"],line_ref,canonical(body)))
            self.k.event(db,p,"cost.observed",{"id":key,"reservation":reservation})
            return {"id":key,**body,"replayed":False}
    def settle(self,token,reservation):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="release":raise Forbidden("release credential required")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db)
            row=db.execute("SELECT o.id,o.body,b.body AS binding,b.hash FROM cost_observation o JOIN cost_binding b ON b.reservation=o.reservation WHERE o.reservation=?",(reservation,)).fetchone()
            if not row:raise Missing("invoice observation absent")
            o=json.loads(row["body"]);b=json.loads(row["binding"])
            if digest(o)!=row["id"] or digest(b)!=row["hash"] or o["binding"]!=row["hash"] or o["reservation"]!=reservation:raise Conflict("cost integrity")
            if p==o["reviewer"]:raise Forbidden("separate settlement reviewer")
            r=db.execute("SELECT * FROM resource_reservation WHERE id=?",(reservation,)).fetchone()
            if r["mission"]!=b["mission"] or r["amount"]!=b["reserved_minor_units"]:raise Conflict("reservation changed")
            amount=o["amount_minor_units"]
            if amount>r["amount"]:return {"settled":False,"overrun_minor_units":amount-r["amount"],"hold_retained":True}
            if r["state"]=="settled":
                if r["actual"]!=amount:raise Conflict("settlement mismatch")
                return {"settled":True,"replayed":True}
            if r["state"]!="held":raise Conflict("unexpected reservation state")
            db.execute("UPDATE resource_reservation SET actual=?,state='settled' WHERE id=?",(amount,reservation))
            self.k.event(db,p,"cost.reconciled",{"id":row["id"],"reservation":reservation,"actual":amount,"currency":b["currency"]})
            return {"settled":True,"replayed":False}
