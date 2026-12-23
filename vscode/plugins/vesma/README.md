# Vesma Agent Memory (VS Code plugin)

The [Vesma](https://github.com/vesmaro/vesma) memory-operations skill set (19 skills) plus two memory-hygiene subagents (vesma-curator, vesma-processor), synced from the canonical integration pack (v6.21.0), plus the bundled MCP connector (`mcp.json`): on every connect it ensures the `vesma` CLI is installed and current, starts the local server plane when it is down, and bridges stdio to it. No plaintext tokens in harness configs — the connector resolves authentication from the vesma CLI's own token store or the house token file.
