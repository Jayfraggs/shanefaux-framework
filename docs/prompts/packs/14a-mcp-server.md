# 14a MCP server
## Before coding
Read the current Python SDK README (https://raw.githubusercontent.com/modelcontextprotocol/python-sdk/main/README.md). Use `mcp` 2.x (`MCPServer`), pinned. Don't copy 1.x FastMCP examples.
## Task
`mcp_server/server.py`, stdio only. Import the existing functions; no duplicated math and no shell strings.
Tools (only those built): detective_grid, detective_measure_plane, detective_measure_depth, detective_measure_fall, detective_physics, detective_card.
- Typed inputs with units and examples; structured output matching the result schema, plus a short text summary.
- Set readOnlyHint false for tools that write files; destructiveHint false; openWorldHint false.
- Errors say what to fix.
## Safety
- Files only under `--root`; resolve real paths; reject traversal and symlink escapes. Outputs go to a new file, never overwrite.
- No tool confirms points or reveals a sealed claim. Those stay human actions outside MCP.
- Logs go to stderr; no image data or location in logs.
