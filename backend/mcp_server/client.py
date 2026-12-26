import sys
from contextlib import asynccontextmanager

from mcp import ClientSession, StdioServerParameters, stdio_client

from backend.config import DATA, ROOT, database_path


class MCPClient:
    def __init__(self, session, tools):
        self.session = session
        self.tools = {tool.name: tool for tool in tools}

    async def call(self, name, **arguments):
        if name not in self.tools:
            raise ValueError(f"未注册工具 {name}")
        result = await self.session.call_tool(name, arguments, read_timeout_seconds=90)
        if result.is_error:
            raise RuntimeError(result.content[0].text)
        if result.structured_content is None:
            raise RuntimeError(f"{name} 未返回结构化数据")
        return result.structured_content


@asynccontextmanager
async def connect_mcp(db_path=None, export_dir=None):
    params = StdioServerParameters(
        command=sys.executable, args=["-X", "utf8", "-m", "backend.mcp_server.server"],
        cwd=str(ROOT), env={"CAREER_COPILOT_DB_PATH": str(db_path or database_path()),
                            "CAREER_COPILOT_EXPORT_DIR": str(export_dir or DATA / "exports")},
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as session:
        await session.initialize()
        yield MCPClient(session, (await session.list_tools()).tools)
