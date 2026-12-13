"""Multi-principal Ed25519 release approval, in addition to the publisher signature.
Distinct credentials and keys do not establish organizational independence.
"""
import json
from .core import canonical,digest,Conflict,Forbidden,Missing
from .governance import Governance
from .package_signing import PackageSigning
from .sealed_evaluation import verify

def statement(package,publisher,approver,key):
    return {"domain":"atlas.package.countersign.v1","package":package,"publisher":publisher,"approver":approver,"key":key}

class PackageQuorum:
    def __init__(self,k):self.k=k
    def install(self,db):
        PackageSigning(self.k).install(db)
        db.execute("CREATE TABLE IF NOT EXISTS package_quorum_policy(slot INTEGER PRIMARY KEY CHECK(slot=1),minimum INTEGER NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS package_countersign(package TEXT NOT NULL,approver TEXT NOT NULL,body TEXT NOT NULL,hash TEXT NOT NULL,PRIMARY KEY(package,approver))")
    def minimum(self,db):
        self.install(db)
        r=db.execute("SELECT minimum FROM package_quorum_policy WHERE slot=1").fetchone()
        return r[0] if r else 0
    def configure(self,token,minimum):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="security":raise Forbidden("security credential required")
        if type(minimum) is not int or not 2<=minimum<=5:raise ValueError("quorum bounds")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db)
            old=self.minimum(db)
            if minimum<old:raise Conflict("quorum cannot weaken")
            if minimum!=old:
                db.execute("INSERT INTO package_quorum_policy VALUES (1,?) ON CONFLICT(slot) DO UPDATE SET minimum=excluded.minimum",(minimum,))
                db.execute("INSERT OR IGNORE INTO package_signing_policy VALUES (1)")
                self.k.event(db,p,"package.quorum_configured",{"minimum":minimum})
            return {"minimum":minimum}
    def countersign(self,token,package,key,signature):
        from .intelligence_packages import IntelligencePackages
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="release":raise Forbidden("release credential required")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db)
            b=IntelligencePackages(self.k).load(db,package)
            if p==b["publisher"]:raise Forbidden("publisher cannot countersign")
            s=PackageSigning(self.k);pub=s.key(db,key,p)
            signed=statement(package,b["publisher"],p,key)
            verify(pub["public"],signed,signature)
            body={"statement":signed,"signature":signature};h=digest(body)
            old=db.execute("SELECT hash FROM package_countersign WHERE package=? AND approver=?",(package,p)).fetchone()
            if old and old[0]!=h:raise Conflict("countersignature immutable")
            if not old:
                if db.execute("SELECT count(*) FROM package_countersign WHERE package=?",(package,)).fetchone()[0]>=8:raise Conflict("countersignature capacity")
                db.execute("INSERT INTO package_countersign VALUES (?,?,?,?)",(package,p,canonical(body),h))
                self.k.event(db,p,"package.countersigned",{"package":package,"key":key,"receipt":h})
            return {"id":h,**body}
    def guard(self,db,package,publisher):
        minimum=self.minimum(db)
        if not minimum:return
        s=PackageSigning(self.k)
        primary=s.guard(db,package,publisher)
        if primary is None:raise Conflict("publisher signature required")
        row=db.execute("SELECT body FROM package_signature WHERE package=?",(package,)).fetchone()
        keys={json.loads(row[0])["statement"]["key"]};principals={publisher}
        for row in db.execute("SELECT * FROM package_countersign WHERE package=?",(package,)):
            b=json.loads(row["body"]);a=b["statement"]
            if digest(b)!=row["hash"] or a!=statement(package,publisher,row["approver"],a["key"]) or a["approver"] in principals or a["key"] in keys:raise Conflict("countersignature integrity")
            # A revoked supplemental key does not satisfy the threshold. Other
            # valid independent approvals may still satisfy it.
            try:pub=s.key(db,a["key"],a["approver"]);verify(pub["public"],a,b["signature"])
            except Conflict:continue
            keys.add(a["key"]);principals.add(a["approver"])
        if len(principals)<minimum:raise Conflict("package signature quorum unavailable")
