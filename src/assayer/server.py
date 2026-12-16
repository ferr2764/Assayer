"""Build the MCP server and run it over stdio."""

import logging
import sys
from importlib.metadata import version
from typing import Any, cast

from mcp.server.mcpserver import MCPServer

from assayer.config import Config
from assayer.errors import ConfigError
from assayer.tools import register_tools


def create_server(config: Config) -> MCPServer:
    # Config has already validated the level name.
    server = MCPServer(
        "assayer", version=version("assayer-mcp"), log_level=cast(Any, config.log_level)
    )
    register_tools(server, config)
    return server


def main() -> int:
    try:
        config = Config.from_env()
    except ConfigError as exc:
        print(f"assayer: {exc}", file=sys.stderr)
        return 2
    # stdout carries the MCP protocol, so logs must go to stderr.
    logging.basicConfig(
        stream=sys.stderr,
        level=config.log_level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # At DEBUG these log whole requests and responses, which hold the user's data.
    for name in ("anthropic", "httpx2", "httpcore2"):
        logging.getLogger(name).setLevel(logging.WARNING)
    create_server(config).run()
    return 0
