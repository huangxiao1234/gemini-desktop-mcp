import asyncio,sys
from pathlib import Path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

async def main():
    spec = StdioServerParameters(command=sys.executable, args=[str(Path(__file__).with_name("server.py"))])
    async with stdio_client(spec) as streams, ClientSession(*streams) as client:
        await client.initialize()
        print([t.name for t in (await client.list_tools()).tools])
        for name, args in [("gemini_status", {})]+([("gemini_task_neon" if "--task" in sys.argv else "gemini_ask", {"timeout_seconds":45,"prompt":"请只返回数字 732 加 18 的结果。不要调用工具或访问文件。"})] if "--send" in sys.argv else []):
            result = await client.call_tool(name,args)
            print(result.content[0].text)
            if result.is_error: raise RuntimeError("MCP failed")

asyncio.run(main())
