# 14b MCP: tests and evaluation
- Protocol tests with an in-memory or subprocess client: list tools, each happy path, each error.
- MCP results equal CLI results for the same seed and inputs.
- Path attacks: `..`, absolute paths, symlinks, overwrite attempts.
- 10 evaluation tasks on synthetic fixtures with single checkable answers, including 3 where the right answer is CANT_TELL.
- README: install and client config, tested with MCP Inspector. Say which clients were actually tried.
