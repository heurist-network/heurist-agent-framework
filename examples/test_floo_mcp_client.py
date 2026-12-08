import asyncio
import os
import sys

project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.append(project_root)

from core.clients.mcp_client import MCPClient  # noqa: E402

# Floo is a remote MCP server (Streamable HTTP) that lets an agent build and run
# production web apps: hosting, Postgres, auth, scheduled jobs and storage.
# Docs: https://getfloo.com/docs/guides/mcp
FLOO_MCP_URL = "https://api.getfloo.com/mcp"


async def main():
    floo_key = os.getenv("FLOO_KEY")
    if not floo_key:
        print("Set the FLOO_KEY environment variable to your Floo API key first.")
        sys.exit(1)

    client = MCPClient()

    try:
        print(f"Connecting to Floo MCP server at {FLOO_MCP_URL}...")
        headers = {"Authorization": f"Bearer {floo_key}"}
        await client.connect_to_streamable_http_server(FLOO_MCP_URL, headers=headers)

        # Print all available tools
        client.print_available_tools()

        # Demonstrate a read-only tool call if Floo exposes it
        list_orgs = client.get_tool_by_name("list_orgs")
        if list_orgs:
            print(f"\nCalling tool: {list_orgs.name}")
            result = await client.call_tool(list_orgs.name, {})
            if result:
                print(client.format_result(result.content))
    except Exception as e:
        print(f"Error: {e}")
        sys.exit(1)
    finally:
        await client.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
