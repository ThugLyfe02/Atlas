"""Execute a locked local DSL on precommitted inputs, with atomic result binding.

No generated code or provider calls. Host identity is trusted; this is not
remote attestation. Output material is retained locally in the task result.
"""
import json
from .core import canonical,digest,Conflict,Forbidden,Missing
from .qualification_lock import QualificationLock
from .treasury import Treasury
from .experiments import transform
from .identity import Identities

class QualifiedExecution:
    def __init__(self,k):self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS qualified_input(mission TEXT NOT NULL,task TEXT NOT NULL,body TEXT NOT NULL,hash TEXT NOT NULL,PRIMARY KEY(mission,task),FOREIGN KEY(mission,task) REFERENCES task(mission,id))")
    def bind(self,mission,task,inputs,actor):
        if actor!="operator":raise Forbidden("operator only")
        if not isinstance(inputs,list) or not 1<=len(inputs)<=100 or any(not isinstance(x,str) or len(x)>1000 for x in inputs):raise ValueError("bounded inputs")
        with self.k.tx() as db:
            from .compiled_execution import CompiledExecution
            if CompiledExecution(self.k).bound(db,mission,task):raise Conflict("compiled binding already exists")
            self.install(db);q=QualificationLock(self.k);lock=q.guard(db,mission)
            if not lock:raise Conflict("qualification lock required")
            t=self.k.task(db,mission,task);spec=json.loads(t["spec"])
            if t["attempt"] or spec["effect"]!="read" or spec.get("verify") is not True or spec.get("local_inference"):raise Conflict("unstarted verified local DSL task required")
            body={"mission":mission,"task":task,"lock":lock,"inputs":inputs};h=digest(body)
            old=db.execute("SELECT hash FROM qualified_input WHERE mission=? AND task=?",(mission,task)).fetchone()
            if old and old[0]!=h:raise Conflict("input binding immutable")
            if not old:
                db.execute("INSERT INTO qualified_input VALUES (?,?,?,?)",(mission,task,canonical(body),h))
                self.k.event(db,actor,"qualified.input_bound",{"mission":mission,"task":task,"id":h})
            return {"id":h,"input_count":len(inputs)}
    def bound(self,db,mission,task):
        self.install(db)
        return db.execute("SELECT body,hash FROM qualified_input WHERE mission=? AND task=?",(mission,task)).fetchone()
    def execute(self,token,mission,task,lease):
        s=Identities(self.k).authenticate(token)
        if s["mission"]!=mission:raise Forbidden("mission scope mismatch")
        with self.k.tx() as db:
            t=self.k._held(db,mission,task,lease,s["backend"],s["principal"])
            row=self.bound(db,mission,task)
            if not row:raise Missing("qualified input absent")
            b=json.loads(row["body"])
            if digest(b)!=row["hash"] or b["mission"]!=mission or b["task"]!=task:raise Conflict("input integrity")
            q=QualificationLock(self.k)
            if q.guard(db,mission)!=b["lock"]:raise Conflict("qualification binding changed")
            lock=json.loads(db.execute("SELECT body FROM qualification_lock WHERE mission=?",(mission,)).fetchone()[0])
            asset,_,_=Treasury(self.k)._usable(db,lock["asset"])
            outputs=[transform(x,asset["program"]) for x in b["inputs"]]
            receipt={"input_hash":row["hash"],"lock":b["lock"],"asset":lock["asset"],"program_hash":digest(asset["program"]),"output_hash":digest(outputs),"attempt":t["attempt"]}
            result={"summary":"Qualified local declarative execution","success":True,"evidence":[],"qualified_receipt":receipt,"outputs":outputs}
            db.execute("UPDATE task SET status='verification',result=?,lease=NULL,expiry=NULL WHERE mission=? AND id=?",(canonical(result),mission,task))
            self.k.event(db,s["principal"],"task.completed",{"mission":mission,"task":task,"status":"verification","result_hash":digest(result),"attempt":t["attempt"]})
            self.k.event(db,s["principal"],"qualified.executed",{"mission":mission,"task":task,"receipt":digest(receipt)})
            self.k._reconcile(db)
            return {"status":"verification","result_hash":digest(result),"output_hash":receipt["output_hash"]}

    def verify_bound_result(self,db,t,result):
        row=self.bound(db,t["mission"],t["id"])
        if not row:return
        b=json.loads(row["body"])
        if digest(b)!=row["hash"] or b["mission"]!=t["mission"] or b["task"]!=t["id"]:raise Conflict("input integrity")
        if QualificationLock(self.k).guard(db,t["mission"])!=b["lock"]:raise Conflict("qualification changed")
        lock=json.loads(db.execute("SELECT body FROM qualification_lock WHERE mission=?",(t["mission"],)).fetchone()[0])
        asset,_,_=Treasury(self.k)._usable(db,lock["asset"])
        outputs=[transform(x,asset["program"]) for x in b["inputs"]]
        receipt={"input_hash":row["hash"],"lock":b["lock"],"asset":lock["asset"],"program_hash":digest(asset["program"]),"output_hash":digest(outputs),"attempt":t["attempt"]}
        if result.get("success") is not True or result.get("qualified_receipt")!=receipt or result.get("outputs")!=outputs:raise Conflict("qualified result reproduction mismatch")
