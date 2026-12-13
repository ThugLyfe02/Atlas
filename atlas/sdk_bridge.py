"""Optional official MCP SDK stdio bridge for mission-scoped workers.

The trusted launcher supplies a scoped workload token via environment. No
operator token, generic dispatch tool, remote listener, or shell execution.
"""
import argparse
import os
from .core import Kernel,Forbidden
from .identity import Identities

def build(k,token):
    from mcp.server.mcpserver import MCPServer
    identities=Identities(k)
    identities.authenticate(token)
    server=MCPServer("ATLAS scoped workforce")
    @server.tool()
    def claim_task(seconds:int=300)->dict:
        """Claim an authorized mission task, or return an empty result."""
        return {"task":identities.dispatch(token,"claim_task",{"seconds":seconds})}
    @server.tool()
    def renew_lease(mission:str,task:str,lease:str,seconds:int=300)->dict:
        """Renew a currently held workload lease."""
        return identities.dispatch(token,"renew_lease",{"mission":mission,"task":task,"lease":lease,"seconds":seconds})
    @server.tool()
    def complete_task(mission:str,task:str,lease:str,success:bool,evidence:list[dict[str,str]],summary:str)->dict:
        """Submit worker-reported evidence; independent review remains required."""
        return identities.dispatch(token,"complete_task",{"mission":mission,"task":task,"lease":lease,"success":success,"evidence":evidence,"summary":summary})
    @server.tool()
    def effect_reserve(mission:str,task:str,lease:str,request_hash:str)->dict:
        """Reserve once before a trusted external adapter dispatches; never retry an ambiguous reservation."""
        return identities.dispatch(token,"effect_reserve",dict(mission=mission,task=task,lease=lease,request_hash=request_hash))
    @server.tool()
    def effect_receipt(handoff:str,lease:str,provider_ref:str,observation:str)->dict:
        """Record a worker observation; not independent reconciliation."""
        return identities.dispatch(token,"effect_receipt",dict(handoff=handoff,lease=lease,provider_ref=provider_ref,observation=observation))
    @server.tool()
    def qualified_execute(mission:str,task:str,lease:str)->dict:
        """Execute only the prebound qualified local program on immutable inputs."""
        return identities.dispatch(token,"qualified_execute",dict(mission=mission,task=task,lease=lease))
    @server.tool()
    def compiled_execute(mission:str,task:str,lease:str)->dict:
        """Execute the prebound qualified pipeline on immutable inputs."""
        return identities.dispatch(token,"compiled_execute",dict(mission=mission,task=task,lease=lease))
    return server

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--db",required=True)
    a=p.parse_args()
    token=os.environ.get("ATLAS_WORKLOAD_TOKEN","")
    if not token.startswith("atlas_w_"):raise Forbidden("scoped workload credential required")
    build(Kernel(a.db),token).run(transport="stdio")
if __name__=="__main__":main()
