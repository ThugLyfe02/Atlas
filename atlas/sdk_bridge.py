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
    return server

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--db",required=True)
    a=p.parse_args()
    token=os.environ.get("ATLAS_WORKLOAD_TOKEN","")
    if not token.startswith("atlas_w_"):raise Forbidden("scoped workload credential required")
    build(Kernel(a.db),token).run(transport="stdio")
if __name__=="__main__":main()
