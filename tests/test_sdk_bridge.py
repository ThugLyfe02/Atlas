import asyncio
import importlib.util
import json
import sys
import tempfile
import unittest
from atlas.core import Kernel,Forbidden
from atlas.identity import Identities
from atlas.sdk_bridge import build

@unittest.skipUnless(importlib.util.find_spec("mcp"),"optional MCP SDK not installed")
class SDKTests(unittest.TestCase):
    def test_scoped_stdio_lifecycle(self):
        from mcp import Client,StdioServerParameters
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db")
            spec={"goal":"fixture","tasks":[{"id":"r","title":"r","instruction":"fixture","kind":"research","effect":"read","verify":True}]}
            mid=k.submit(spec,"fixture","operator")["id"]
            other=k.submit(spec,"other","operator")["id"]
            token=Identities(k).issue("sdk-worker","rakazo",mid,600,"operator")
            params=StdioServerParameters(command=sys.executable,args=["-m","atlas.sdk_bridge","--db",str(k.path)],env={"ATLAS_WORKLOAD_TOKEN":token})
            async def scenario():
                async with Client(params) as client:
                    tools=await client.list_tools()
                    self.assertEqual({t.name for t in tools.tools},{"claim_task","renew_lease","complete_task","effect_reserve","effect_receipt","qualified_execute","compiled_execute"})
                    result=await client.call_tool("claim_task",{})
                    self.assertFalse(result.is_error)
                    value=result.structured_content or json.loads(result.content[0].text)
                    job=value["task"]
                    self.assertEqual(job["mission"],mid)
                    denied_qualified=await client.call_tool("qualified_execute",{"mission":other,"task":"r","lease":job["lease"]})
                    self.assertTrue(denied_qualified.is_error)
                    missing_binding=await client.call_tool("qualified_execute",{"mission":mid,"task":"r","lease":job["lease"]})
                    self.assertTrue(missing_binding.is_error)
                    denied_compiled=await client.call_tool("compiled_execute",{"mission":other,"task":"r","lease":job["lease"]})
                    self.assertTrue(denied_compiled.is_error)
                    denied_effect=await client.call_tool("effect_reserve",{"mission":mid,"task":job["task"]["id"],"lease":job["lease"],"request_hash":"a"*64})
                    self.assertTrue(denied_effect.is_error)
                    args={"mission":mid,"task":job["task"]["id"],"lease":job["lease"],"success":True,"summary":"fixture","evidence":[{"source":"fixture","observation":"fixture"}]}
                    denied=await client.call_tool("complete_task",{**args,"mission":other})
                    self.assertTrue(denied.is_error)
                    done=await client.call_tool("complete_task",args)
                    self.assertFalse(done.is_error)
                    Identities(k).revoke("sdk-worker","operator")
                    denied=await client.call_tool("claim_task",{})
                    self.assertTrue(denied.is_error)
            asyncio.run(scenario())
    def test_invalid_credential(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(Forbidden):build(Kernel(d+"/db"),"operator")
