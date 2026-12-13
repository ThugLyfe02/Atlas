"""Verify seven new source checkouts; no installation or upstream execution."""
import json
import re
from scripts.verify_upstreams import ROOT,git
def verify():
    records=json.loads((ROOT/"cognitive.lock.json").read_text())
    expected={"vendor/hindsight","vendor/graphiti","vendor/nemo-gym","vendor/oasis","vendor/lean4","vendor/ray","vendor/vllm"}
    if {r["path"] for r in records}!=expected or len(records)!=7: raise RuntimeError("inventory mismatch")
    for r in records:
        path=r["path"]; pin=r["commit"]; checkout=ROOT/path
        if not re.fullmatch("[0-9a-f]{40}",pin) or git("ls-tree","HEAD","--",path)!=f"160000 commit {pin}\t{path}": raise RuntimeError("pin mismatch "+path)
        if not (checkout/".git").exists() or git("rev-parse","HEAD",cwd=checkout)!=pin: raise RuntimeError("checkout mismatch "+path)
        if git("status","--porcelain","--untracked-files=no",cwd=checkout): raise RuntimeError("dirty checkout "+path)
        if git("config","--file",".gitmodules","--get",f"submodule.{path}.url")!=r["url"]: raise RuntimeError("URL mismatch "+path)
        texts=[p.read_text(errors="replace").lower() for p in checkout.iterdir() if p.is_file() and p.name.lower().startswith(("license","copying"))]
        marker="permission is hereby granted" if r["license"]=="MIT" else "apache license"
        if not any(marker in t for t in texts): raise RuntimeError("license text absent "+path)
    return {"verified":len(records),"runtime_qualified":0}
if __name__=="__main__": print(json.dumps(verify()))
