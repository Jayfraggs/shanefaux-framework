# Claim Detective MCP Server

A stdio-only Model Context Protocol server built on **`mcp==2.4.1`** (`MCPServer`). Wraps existing `claim-detective/scripts/` functions directly with zero duplicated math, zero shell strings, and a strict `--root` filesystem jail.

## Requirements

- Python **3.11+** (required by `mcp` 2.x)
- Core dependencies from [`../requirements.txt`](../requirements.txt) plus [`requirements.txt`](requirements.txt)

## Install

```bash
python3 -m pip install -r requirements.txt -r mcp_server/requirements.txt
```

## Run (stdio)

```bash
python3 mcp_server/server.py --root /path/to/allowed/workdir
```

## Exposed tools

| Tool | Writes files | Annotations |
| --- | --- | --- |
| `detective_grid` | yes (new file only) | `readOnlyHint=false`, `destructiveHint=false`, `openWorldHint=false` |
| `detective_measure_plane` | no | `readOnlyHint=true`, `destructiveHint=false`, `openWorldHint=false` |
| `detective_measure_depth` | no | `readOnlyHint=true`, `destructiveHint=false`, `openWorldHint=false` |
| `detective_measure_fall` | no | `readOnlyHint=true`, `destructiveHint=false`, `openWorldHint=false` |
| `detective_physics` | no | `readOnlyHint=true`, `destructiveHint=false`, `openWorldHint=false` |
| `detective_card` | yes (new file only) | `readOnlyHint=false`, `destructiveHint=false`, `openWorldHint=false` |

No tool confirms `"auto"` points or reveals a sealed claim; those remain human actions outside MCP.

## Client configuration example (stdio)

```json
{
  "mcpServers": {
    "claim-detective": {
      "command": "python3",
      "args": ["/ABS/PATH/TO/shanefaux-framework/mcp_server/server.py", "--root", "/ABS/PATH/TO/WORKDIR"]
    }
  }
}
```

## MCP Inspector

```bash
npx @modelcontextprotocol/inspector python3 mcp_server/server.py --root /path/to/workdir
```

## What was actually tested

- Tested in-memory via `mcp.Client(create_server(tmp_path))` in [`claim-detective/tests/test_mcp_server.py`](../claim-detective/tests/test_mcp_server.py) (tool listing, annotations, happy paths, error paths, CLI parity, path-traversal/symlink/overwrite attacks, and 10 synthetic evaluation tasks including 3 `CANT_TELL`).
- External desktop clients (Claude Desktop, Cursor, VS Code) and the interactive MCP Inspector UI were **not** launched in this headless environment.
