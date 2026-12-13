"""Mission-scoped compiled capability execution, with immutable inputs and replay.
No external effects or arbitrary code. Existing kernel authority remains mandatory.
"""
import json
from .core import canonical,digest,Conflict,Forbidden,Missing
from .capability_compiler import CapabilityCompiler
from .qualified_execution import QualifiedExecution
from .identity import Identities

class CompiledExecution:
    def __init__(self,k):self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS compiled_task(mission TEXT NOT NULL,task TEXT NOT NULL,body TEXT NOT NULL,hash TEXT NOT NULL,PRIMARY KEY(mission,task),FOREIGN KEY(mission,task) REFERENCES task(mission,id))")
    def bound(self,db,mission,task):
        self.install(db)
        return db.execute("SELECT body,hash FROM compiled_task WHERE mission=? AND task=?",(mission,task)).fetchone()
    def qualification(self,db,receipt):
        c=CapabilityCompiler(self.k);c.install(db)
        row=db.execute("SELECT body,plan,suite FROM compiled_qualification WHERE id=?",(receipt,)).fetchone()
        if not row:raise Missing("compiled qualification absent")
        b=json.loads(row["body"])
        if digest(b)!=receipt or b["plan"]!=row["plan"] or b["suite"]!=row["suite"] or b["authority"]!="none" or not b["eligible"]:raise Conflict("compiled qualification unavailable")
        from .qualification_freshness import QualificationFreshness
        QualificationFreshness(self.k).guard(db,"composition",receipt)
        _,programs=c.load(db,b["plan"])
        return b,programs
    def bind(self,mission,task,receipt,inputs,actor):
        if actor!="operator":raise Forbidden("operator only")
        if not isinstance(inputs,list) or not 1<=len(inputs)<=100 or any(not isinstance(x,str) or len(x)>1000 for x in inputs):raise ValueError("bounded inputs")
        with self.k.tx() as db:
            self.install(db)
            t=self.k.task(db,mission,task);spec=json.loads(t["spec"])
            if t["attempt"] or spec["effect"]!="read" or spec.get("verify") is not True or spec.get("local_inference"):raise Conflict("unstarted verified local task required")
            if QualifiedExecution(self.k).bound(db,mission,task):raise Conflict("single capability binding already exists")
            q,_=self.qualification(db,receipt)
            b={"mission":mission,"task":task,"spec_hash":t["hash"],"qualification":receipt,"plan":q["plan"],"inputs":inputs}
            h=digest(b);old=self.bound(db,mission,task)
            if old and old["hash"]!=h:raise Conflict("compiled binding immutable")
            if not old:
                db.execute("INSERT INTO compiled_task VALUES (?,?,?,?)",(mission,task,canonical(b),h))
                self.k.event(db,actor,"compiled.bound",{"mission":mission,"task":task,"id":h})
            return {"id":h,"input_count":len(inputs)}
    def guard(self,db,t):
        row=self.bound(db,t["mission"],t["id"])
        if not row:return None
        b=json.loads(row["body"])
        if digest(b)!=row["hash"] or (b["mission"],b["task"],b["spec_hash"])!=(t["mission"],t["id"],t["hash"]):raise Conflict("compiled binding integrity")
        q,programs=self.qualification(db,b["qualification"])
        if q["plan"]!=b["plan"]:raise Conflict("compiled plan mismatch")
        return b,row["hash"],programs
    def reproduce(self,db,t):
        bound=self.guard(db,t)
        if not bound:raise Missing("compiled task absent")
        b,h,programs=bound
        outputs=[CapabilityCompiler.apply(programs,x) for x in b["inputs"]]
        receipt={"binding":h,"plan":b["plan"],"qualification":b["qualification"],"input_hash":digest(b["inputs"]),"output_hash":digest(outputs),"attempt":t["attempt"]}
        return {"summary":"Qualified compiled local execution","success":True,"evidence":[],"compiled_receipt":receipt,"outputs":outputs}
    def execute(self,token,mission,task,lease):
        s=Identities(self.k).authenticate(token)
        if s["mission"]!=mission:raise Forbidden("mission scope mismatch")
        with self.k.tx() as db:
            t=self.k._held(db,mission,task,lease,s["backend"],s["principal"])
            result=self.reproduce(db,t);h=digest(result)
            db.execute("UPDATE task SET status='verification',result=?,lease=NULL,expiry=NULL WHERE mission=? AND id=?",(canonical(result),mission,task))
            self.k.event(db,s["principal"],"task.completed",{"mission":mission,"task":task,"status":"verification","result_hash":h,"attempt":t["attempt"]})
            self.k.event(db,s["principal"],"compiled.task_executed",{"mission":mission,"task":task,"receipt":digest(result["compiled_receipt"])})
            self.k._reconcile(db)
            return {"status":"verification","result_hash":h,"output_hash":result["compiled_receipt"]["output_hash"]}
    def verify(self,db,t,result):
        if self.bound(db,t["mission"],t["id"]) and self.reproduce(db,t)!=result:raise Conflict("compiled result reproduction mismatch")
