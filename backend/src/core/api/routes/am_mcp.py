from fastapi import APIRouter, Depends

from src.common.context_vars.user_context import get_user_laui
from src.core.am.service import AgentManager, get_agent_manager
from src.core.celery.client import APIClient


am_mcp = APIRouter()


@am_mcp.get("/mcp/tools")
async def list_mcp_tools(agent_manager: AgentManager = Depends(get_agent_manager)):
    """The calling user's available MCP tools (self-tools already stripped),
    tagged by source (``mcp`` vs AM's own ``builtin`` registry) — feeds the
    tool-allowlist picker in the agent editor."""
    from src.core.am.celery.engine.tools import BUILTIN_TOOLS
    from src.core.am.mcp.client import AMMCPClient

    # List the tools as the caller: MCP Access decides which tools each person has.
    token = await agent_manager.get_access_token(get_user_laui())
    api_client = APIClient(base_url=agent_manager.am_config.api_client_base_url)
    try:
        async with AMMCPClient(token, agent_manager.am_config, api_client=api_client) as mcp:
            mcp_tools = await mcp.tools_for_model()
    finally:
        await api_client.close()
    tools = [{**t, "source": "mcp"} for t in mcp_tools]
    tools += [
        {
            "name": name,
            "description": spec["description"],
            "input_schema": spec["input_schema"],
            "source": "builtin",
        }
        for name, spec in BUILTIN_TOOLS.items()
    ]
    from src.core.am.celery.engine.google_workspace import GOOGLE_TOOLS

    tools += [
        {
            "name": name,
            "description": desc,
            "input_schema": {"type": "object", "properties": {}},
            "source": "mcp",
        }
        for name, desc in GOOGLE_TOOLS.items()
    ]
    return {"tools": tools}
