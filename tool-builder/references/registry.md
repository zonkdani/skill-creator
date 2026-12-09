# Tool Registry

`scripts/registry.py` maintains `registry.json` (next to the skill root by
default) plus `registry-backups/<tool>/v<N>/` snapshots.

## Commands

```
python3 scripts/registry.py register <tool-file> --spec <spec.json>
python3 scripts/registry.py update   <tool-file> --spec <spec.json>   # new version
python3 scripts/registry.py list
python3 scripts/registry.py show <name>
python3 scripts/registry.py rollback <name> [--version N]             # default: previous
python3 scripts/registry.py verify                                    # hash-check all tools
```

## Record structure

Each tool entry holds `current_version` and a `versions` list. Every version
records: `version`, absolute `path`, `sha256` checksum, `spec` path,
`description`, `language`, `tags`, `registered_at` (UTC), and `backup_dir`.

## Safety properties

- `register`/`update` never delete anything; each version gets a file backup
  before the registry is written (write is atomic via temp-file + rename).
- `rollback` restores the backed-up file bytes and points `current_version`
  at the target; the full history is preserved.
- `verify` recomputes the SHA-256 of every registered tool's current file
  and compares it with the recorded hash; it reports `changed`/`missing`
  tools and exits non-zero. Run it after an upgrade or a restore to prove
  existing tools are untouched.
- Registries and backups stay inside the skill directory (or `--registry` /
  `--backup-dir`); they are excluded from packaging and from audits of
  generated-code directories.
