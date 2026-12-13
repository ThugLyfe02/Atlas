"""Optional fail-closed local OPA subprocess gate.
The trusted host supplies an absolute binary path and immutable policy file.
No shell, user-specified command, remote endpoint, or authority escalation.
"""
import json
import os
import subprocess
from pathlib import Path
from .core import canonical,Conflict

class OPA:
    def __init__(self,binary,policy):
        self.binary=Path(binary)
        self.policy=Path(policy)
        if not self.binary.is_absolute() or not self.policy.is_absolute():
            raise ValueError("absolute trusted paths required")
    def allow(self,request):
        if not self.binary.is_file() or not self.policy.is_file(): return False
        try:
            p=subprocess.run([str(self.binary),"eval","--format=json","--stdin-input","--data",str(self.policy),"data.atlas.mission.allow"],input=canonical(request),text=True,capture_output=True,timeout=2,env={"PATH":"/usr/bin:/bin","LANG":"C"},check=False)
            if p.returncode!=0 or len(p.stdout)>65536:return False
            result=json.loads(p.stdout)
            return result["result"][0]["expressions"][0]["value"] is True
        except (OSError,ValueError,TypeError,KeyError,IndexError,subprocess.TimeoutExpired):
            return False

def claim_allowed(spec,backend,attempt):
    binary=os.environ.get("ATLAS_OPA_BINARY")
    policy=os.environ.get("ATLAS_OPA_POLICY")
    if binary is None and policy is None:return True
    if not binary or not policy:return False
    try:
        return OPA(binary,policy).allow({"operation":"claim","effect":spec["effect"],"backend":backend,"attempt":attempt,"verified_required":spec.get("verify",False)})
    except ValueError:return False
