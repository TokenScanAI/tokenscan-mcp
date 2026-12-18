# TokenAPI Scan MCP Server

MCP server for verifying AI API relay services. Query real-time verification status, success rates, and trust data for 240+ relay providers.

## Tools

### `verify_relay`
Check if a relay site is verified and get its trust level.

### `search_relays`
Search for relay sites by name or keyword.

### `relay_details`
Get detailed verification statistics for a relay.

### `verify_provider` (0.3.0)
Evidence-based provider check: trust, success rate, detection counts, service status, graveyard record.

### `best_price` (0.3.0)
Per-provider public quotes for a model (fresh within N days) with timestamps — data only, no recommendation.

### `compare_models` (0.3.0)
Price bands + evidence stats for several models (comma-separated ids).

### `compliance_search` (0.3.0)
Search China generative AI filing registry (1,245 filings + 955 registrations).

### `graveyard_lookup` (0.3.0)
Search unreachable / discontinued relay records (observable signals only).

## Usage with Claude Code

```json
{
  "mcpServers": {
    "tokenscan": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/TokenScanAI/tokenscan-mcp.git", "tokenscan-mcp"]
    }
  }
}
```

Or install directly: `pip install git+https://github.com/TokenScanAI/tokenscan-mcp.git`
