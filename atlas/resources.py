"""Durable conservative reservation ledger. Accounting only, not provider metering."""
from .core import Forbidden, Conflict, Missing, digest, canonical, require_text

class Resources:
    def __init__(self,k): self.k=k
    def install(self,db):
        db.execute('CREATE TABLE IF NOT EXISTS resource_cap(mission TEXT PRIMARY KEY REFERENCES mission(id), cap INTEGER NOT NULL)')
        db.execute('CREATE TABLE IF NOT EXISTS resource_reservation(id TEXT PRIMARY KEY, mission TEXT NOT NULL REFERENCES resource_cap(mission), amount INTEGER NOT NULL, actual INTEGER, state TEXT NOT NULL)')
    def _op(self,actor):
        if actor!='operator': raise Forbidden('operator only')
    def configure(self,mission,cap,actor):
        self._op(actor)
        if type(cap) is not int or not 1<=cap<=10**12: raise ValueError('invalid resource cap')
        with self.k.tx() as db:
            self.install(db)
            if not db.execute('SELECT 1 FROM mission WHERE id=?',(mission,)).fetchone(): raise Missing('unknown mission')
            old=db.execute('SELECT cap FROM resource_cap WHERE mission=?',(mission,)).fetchone()
            if old and old[0]!=cap: raise Conflict('cap immutable')
            if not old:
                db.execute('INSERT INTO resource_cap VALUES(?,?)',(mission,cap)); self.k.event(db,actor,'resource.configured',{'mission':mission,'cap':cap})
        return {'cap':cap}
    def _status(self,db,mission):
        row=db.execute('SELECT cap FROM resource_cap WHERE mission=?',(mission,)).fetchone()
        if not row: raise Missing('no resource cap')
        held,spent=db.execute("SELECT coalesce(sum(CASE WHEN state='held' THEN amount ELSE 0 END),0),coalesce(sum(CASE WHEN state='settled' THEN actual ELSE 0 END),0) FROM resource_reservation WHERE mission=?",(mission,)).fetchone()
        return {'cap':row[0],'held':held,'spent':spent,'available':row[0]-held-spent}
    def reserve(self,mission,key,amount,actor):
        self._op(actor); key=require_text(key,'key',128)
        if type(amount) is not int or not 1<=amount<=10**12: raise ValueError('invalid amount')
        rid=digest([mission,key])
        with self.k.tx() as db:
            self.install(db); s=self._status(db,mission); old=db.execute('SELECT * FROM resource_reservation WHERE id=?',(rid,)).fetchone()
            if old:
                if old['amount']!=amount: raise Conflict('reservation mismatch')
                return {'id':rid,'state':old['state'],'replayed':True}
            if amount>s['available']: raise Conflict('resource budget exceeded')
            db.execute("INSERT INTO resource_reservation VALUES(?,?,?,NULL,'held')",(rid,mission,amount)); self.k.event(db,actor,'resource.reserved',{'id':rid,'mission':mission,'amount':amount})
        return {'id':rid,'state':'held','replayed':False}
    def settle(self,reservation,actual,actor):
        self._op(actor)
        if type(actual) is not int or actual<0: raise ValueError('invalid actual')
        with self.k.tx() as db:
            self.install(db); r=db.execute('SELECT * FROM resource_reservation WHERE id=?',(reservation,)).fetchone()
            if not r: raise Missing('unknown reservation')
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cost_binding'").fetchone() and db.execute('SELECT 1 FROM cost_binding WHERE reservation=?',(reservation,)).fetchone(): raise Conflict('credential-separated cost settlement required')
            if actual>r['amount']: raise Conflict('overrun requires external reconciliation; hold retained')
            if r['state']=='settled':
                if r['actual']!=actual: raise Conflict('settlement mismatch')
                return {'settled':True,'replayed':True}
            db.execute("UPDATE resource_reservation SET actual=?,state='settled' WHERE id=?",(actual,reservation)); self.k.event(db,actor,'resource.settled',{'id':reservation,'actual':actual})
        return {'settled':True,'replayed':False}
    def status(self,mission,actor):
        self._op(actor)
        with self.k.tx() as db:
            self.install(db); return self._status(db,mission)
