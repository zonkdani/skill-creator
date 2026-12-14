# Knowledge Base Format

Persistent memory of previous errors and proven solutions, stored as JSON at
`<state-dir>/knowledge.json` (default `.self-healing/knowledge.json`).

```json
{
  "version": 1,
  "entries": [
    {
      "signature": "rate_limit:a1b2c3d4e5",
      "category": "rate_limit",
      "solution": "backoff_retry with 2s base delay succeeded",
      "attempts": 4,
      "successes": 3,
      "created": "2025-01-01T00:00:00Z",
      "last_seen": "2025-01-02T00:00:00Z"
    }
  ]
}
```

Rules:

- `signature` comes from `diagnose.signature_for(category, error_text)` —
  normalized, so numbers/paths/UUIDs don't fragment entries.
- Solutions are ranked by success rate, ties by recency. Entries with zero
  successes are still returned (flagged `proven: false`) so they can be tried
  and their outcome recorded.
- The knowledge base stores signatures and solution descriptions only —
  never credentials, tokens, file contents, or raw secret values.
- Use `scripts/knowledge.py lookup|record|stats` instead of editing the file
  by hand; writes are atomic (temp file + rename).

See `assets/templates/knowledge.example.json` for a worked example.
