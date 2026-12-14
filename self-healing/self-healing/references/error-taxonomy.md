# Error Taxonomy

Categories produced by `scripts/diagnose.py`. Order matters: more specific
categories are matched first. Each category lists typical signatures, root
causes, and whether a plain retry can help.

| Category | Typical signatures | Root causes | Retryable |
| --- | --- | --- | --- |
| `rate_limit` | "rate limit", HTTP 429, "too many requests", "quota exceeded" | quota exhausted; too many parallel requests | yes (with backoff) |
| `timeout` | "timed out", ETIMEDOUT, HTTP 408, "deadline exceeded" | slow upstream; client timeout too small | yes |
| `network_error` | ECONNREFUSED, ECONNRESET, ENOTFOUND, "no such host", TLS/cert errors | offline network, DNS failure, upstream down, TLS path problem | yes |
| `permission_error` | "permission denied", EACCES/EPERM, "access denied", "forbidden" | insufficient file or API permissions | no — needs approval or an authorized alternative |
| `dependency_error` | ModuleNotFoundError, ImportError, "command not found" | missing module, missing CLI tool, version conflict | no — needs recovery strategy |
| `config_error` | JSONDecodeError, YAMLError, KeyError, "missing key", unset env var | malformed config, missing key/value, wrong type | no |
| `api_error` | HTTP 400/401/403/404/5xx, "invalid api key", "bad request" | bad credentials, malformed payload, upstream 5xx | 5xx only |
| `script_error` | Traceback, SyntaxError, NameError, non-zero exit | bug in script, unhandled input | no |
| `unknown` | anything unmatched | needs more context | no |

## Signatures

Every diagnosis produces a stable `signature` (`<category>:<hash>`) computed
from the normalized message: lowercased, with numbers, hex strings, UUIDs,
and file paths replaced by placeholders. The same underlying error produces
the same signature across runs, which is what the knowledge base keys on.
Never put secrets into error text; the knowledge base stores signatures and
solution descriptions only.
