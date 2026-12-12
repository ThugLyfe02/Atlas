"""Check Twenty source pin and mixed-license boundary; never run upstream code."""
import json
from scripts.verify_upstreams import ROOT,git
def verify():
    r=json.loads((ROOT/"crm.lock.json").read_text()); path=r["path"]; pin=r["commit"]
    if path!="vendor/twenty" or r["url"]!="https://github.com/twentyhq/twenty.git": raise RuntimeError("unexpected source")
    if git("ls-tree","HEAD","--",path)!=f"160000 commit {pin}\t{path}": raise RuntimeError("gitlink mismatch")
    checkout=ROOT/path
    if git("rev-parse","HEAD",cwd=checkout)!=pin or git("status","--porcelain","--untracked-files=no",cwd=checkout): raise RuntimeError("checkout mismatch")
    if git("config","--file",".gitmodules","--get",f"submodule.{path}.url")!=r["url"]: raise RuntimeError("URL mismatch")
    text=(checkout/"LICENSE").read_text().lower()
    for marker in ("agplv3","commercial license","twenty application exception","mit license"):
        if marker not in text: raise RuntimeError("license boundary changed")
    return {"verified":1,"runtime_qualified":0}
if __name__=="__main__": print(json.dumps(verify()))
