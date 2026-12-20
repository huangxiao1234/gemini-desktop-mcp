import asyncio
import sys
from pathlib import Path
from uuid import uuid4
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def call(name, **kwargs):
    spec = StdioServerParameters(command=sys.executable, args=[str(Path(__file__).with_name("server.py"))])
    async with stdio_client(spec) as streams, ClientSession(*streams) as client:
        await client.initialize()
        result = await client.call_tool(name, kwargs)
        if result.is_error:
            raise RuntimeError(result.content[0].text)
        return result.content[0].text


async def main():
    sid = "test-" + uuid4().hex[:10]
    print(sid, flush=True)
    word = uuid4().hex[:8]
    await call("gemini_new_session", session_id=sid, prompt=f"请记住本次测试词 {word}，只回复收到。不要使用工具。")
    await call("gemini_ask", prompt="请只回复 OK，不要使用任何工具。")
    await call("gemini_resume", session_id=sid)
    reply = await call("gemini_continue", session_id=sid, prompt="请只回复我上一轮给你的测试词。不要使用工具。")
    assert word in reply.lower(), "Context check failed"
    print("Session restored across MCP restarts and chat switch")


if __name__ == "__main__":
    asyncio.run(main())
