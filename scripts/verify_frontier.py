"""Verify source pins without installing or executing third-party code."""
import json
import re
from scripts.verify_upstreams import ROOT, git

def verify():
    records=json.loads((ROOT/"frontier.lock.json").read_text())
    expected={"vendor/gepa","vendor/openhands","vendor/promptfoo","vendor/temporal","vendor/dspy"}
    if {r["path"] for r in records}!=expected or len(records)!=len(expected): raise RuntimeError("frontier inventory mismatch")
    for r in records:
        path=r["path"]; pin=r["commit"]
        if not re.fullmatch("[0-9a-f]{40}",pin): raise RuntimeError("invalid pin")
        if git("ls-tree","HEAD","--",path)!=f"160000 commit {pin}\t{path}": raise RuntimeError("gitlink mismatch")
        checkout=ROOT/path
        if not (checkout/".git").exists() or git("rev-parse","HEAD",cwd=checkout)!=pin: raise RuntimeError("checkout mismatch")
        if git("status","--porcelain","--untracked-files=no",cwd=checkout): raise RuntimeError("dirty checkout")
        if git("config","--file",".gitmodules","--get",f"submodule.{path}.url")!=r["url"]: raise RuntimeError("URL mismatch")
        licenses=[p for p in checkout.iterdir() if p.is_file() and p.name.lower().startswith(("license","copying"))]
        if not any("permission is hereby granted" in p.read_text(errors="replace").lower() for p in licenses): raise RuntimeError("MIT license text missing: "+path)
    return {"verified":len(records),"runtime_qualified":0}

if __name__=="__main__": print(json.dumps(verify()))
