"""Bounded subprocess evaluation of the existing declarative DSL.

Process separation is not a security sandbox or independent host. The trusted
parent supplies frozen cases and programs; no database or credentials are passed.
"""
import json
import os
import subprocess
import sys
from pathlib import Path
from .core import canonical,digest,Conflict
from .experiments import transform

def evaluate(request):
    if not isinstance(request,dict) or set(request)!={"programs","cases"}:raise ValueError("request schema")
    programs=request["programs"];cases=request["cases"]
    if not isinstance(programs,list) or not 2<=len(programs)<=4:raise ValueError("program count")
    if not isinstance(cases,list) or not 1<=len(cases)<=2000:raise ValueError("case count")
    for p in programs:transform("",p)
    results=[]
    for c in cases:
        if set(c)!={"id","input","expected","critical"} or not isinstance(c["id"],str) or type(c["critical"]) is not bool or not isinstance(c["input"],str) or not isinstance(c["expected"],str) or len(c["input"])>1000 or len(c["expected"])>3000:raise ValueError("case schema")
        results.append({"id":c["id"],"correct":[transform(c["input"],p)==c["expected"] for p in programs]})
    return {"request":digest(request),"results":results}

def run(programs,cases):
    request={"programs":programs,"cases":[{k:c[k] for k in ("id","input","expected","critical")} for c in cases]}
    data=canonical(request)
    if len(data.encode())>10_000_000:raise ValueError("evaluation request bound")
    # -I removes user site and environment import injection. Bootstrap only the
    # checked-out trusted package root; no user-selected executable or arguments.
    root=str(Path(__file__).resolve().parent.parent)
    bootstrap="import sys;sys.path.insert(0,sys.argv[1]);from atlas.evaluator_process import main;main()"
    try:
        p=subprocess.run([sys.executable,"-I","-c",bootstrap,root],input=data,text=True,capture_output=True,timeout=15,env={"PATH":os.defpath,"PYTHONIOENCODING":"utf-8"})
    except (OSError,subprocess.TimeoutExpired) as exc:raise Conflict("evaluation process unavailable") from exc
    if p.returncode or len(p.stdout)>2_000_000:raise Conflict("evaluation process failed")
    try:receipt=json.loads(p.stdout)
    except ValueError as exc:raise Conflict("invalid evaluation receipt") from exc
    return validate_receipt(request,receipt)

def validate_receipt(request,receipt):
    if not isinstance(receipt,dict) or set(receipt)!={"request","results"} or receipt["request"]!=digest(request):raise Conflict("evaluation request mismatch")
    rows=receipt["results"]
    if not isinstance(rows,list) or len(rows)!=len(request['cases']):raise Conflict("evaluation result count")
    for row,c in zip(rows,request['cases']):
        if not isinstance(row,dict) or set(row)!={"id","correct"} or row["id"]!=c["id"] or not isinstance(row["correct"],list) or len(row["correct"])!=len(request['programs']) or any(type(x) is not bool for x in row["correct"]):raise Conflict("evaluation result schema")
    return receipt

def main():
    raw=sys.stdin.read(10_000_001)
    if len(raw.encode())>10_000_000:raise ValueError("request bound")
    print(canonical(evaluate(json.loads(raw))))
if __name__=="__main__":main()
