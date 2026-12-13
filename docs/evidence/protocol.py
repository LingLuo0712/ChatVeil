# Local stdio probe only. No raw chat, approval authority or key.
import sys,asyncio,uuid
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server.fastmcp import FastMCP
server=FastMCP('synthetic')
rows=['「姓名01」你好','请联系「电话02」']
pending={}
@server.tool()
def query()->int:return len(rows)
@server.tool()
def read(start:int,count:int)->list[str]:
    if not 0<=start<len(rows) or not 0<count<=len(rows):return []
    return rows[start:start+count]
@server.tool()
def request(mid:int,code:str,reason:str)->str:
    if not 0<=mid<len(rows) or code not in ['姓名01','电话02'] or '「'+code+'」' not in rows[mid] or not reason:return 'denied'
    rid=uuid.uuid4().hex
    pending[rid]='pending'
    return rid
@server.tool()
def status(rid:str)->str:return pending.get(rid,'denied')
async def test():
    cfg=StdioServerParameters(command=sys.executable,args=[__file__,'fixture'])
    async with stdio_client(cfg) as streams,ClientSession(*streams) as s:
        init=await s.initialize()
        methods=[t.name for t in (await s.list_tools()).tools]
        assert set(methods)=={'query','read','request','status'}
        print('protocol',init.protocolVersion,methods)
        async def invoke(name,**kw):
            r=await s.call_tool(name,kw)
            assert not r.isError
            return [v.text for v in r.content]
        assert await invoke('query')==['2']
        assert await invoke('read',start=0,count=2)==rows
        assert await invoke('read',start=1,count=1)==rows[1:]
        assert await invoke('read',start=-1,count=1)==[]
        assert await invoke('request',mid=0,code='电话02',reason='test')==['denied']
        rid,=await invoke('request',mid=0,code='姓名01',reason='test')
        assert await invoke('status',rid=rid)==['pending']
        assert await invoke('status',rid='unknown')==['denied']
        for name in ('approve','decrypt'):
            assert (await s.call_tool(name,{})).isError
        print('PASS range, order, reject invalid scope, pending, unknown denied, no approve/decrypt tools')
if __name__=='__main__':
    if len(sys.argv)>1:server.run(transport='stdio')
    else:asyncio.run(test())
