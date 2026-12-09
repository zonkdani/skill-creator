# Installing tool-builder

## Requirements

- Python 3.8+ (standard library only; no pip installs needed for the skill itself)
- Host agent (Muse) with file-read and local-script-execution support
- Optional runtimes for generated tools: `bash`, `node` (checked by `scripts/check_env.py`)

## Install

1. Unzip `tool-builder.zip` into your agent's skills directory, or clone this
   repository and copy the `tool-builder/` folder there. The folder name must
   stay `tool-builder` (the skill `name` must match the directory name).
2. Verify the environment:

   ```
   python3 tool-builder/scripts/check_env.py
   ```

3. Validate and audit the skill (uses the sibling skill-creator scripts):

   ```
   python3 skill-creator/scripts/validate_skill.py tool-builder
   python3 skill-creator/scripts/audit_skill.py tool-builder
   ```

4. Run the skill's own test suite (loopback mock API only, no external network):

   ```
   python3 tool-builder/tests/run_tests.py
   ```

## Quick start

```
# 1. Generate a tool from an example spec
python3 tool-builder/scripts/generate_tool.py \
  --spec tool-builder/assets/examples/weather_lookup_spec.json \
  --output /tmp/tools

# 2. Register it (creates registry.json + registry-backups/)
python3 tool-builder/scripts/registry.py register /tmp/tools/weather-lookup.py \
  --spec tool-builder/assets/examples/weather_lookup_spec.json

# 3. Test it against the local mock API
python3 tool-builder/scripts/test_tool.py /tmp/tools/weather-lookup.py --mock

# 4. Audit it
python3 tool-builder/scripts/audit_tool.py /tmp/tools/weather-lookup.py
```

`--output` takes a directory, not a file path. The generated tool is named after the spec's `name` field (`weather-lookup.py` here), with a `docs/` folder created next to it.

## Quick start (v2 multi-action)

Version 2 specs (`"version": "2"`) generate one tool with many actions,
workflows, and JSON-RPC support. The bundled example exercises HTTP lookup,
offset pagination, JSON-RPC chain id, batch balances, and a conditional
workflow — all against the loopback fixtures:

```
# 1. Generate the v2 example (mock ports 8765/8766 are the spec defaults)
python3 tool-builder/scripts/generate_tool.py \
  --spec tool-builder/assets/examples/multi_action_example_spec.json \
  --output /tmp/tools

# 2. Run its regression tests against the loopback mocks
#    (start both fixtures first: tests/fixtures/mock_api.py on 8765,
#     tests/fixtures/mock_rpc.py on 8766)
python3 tool-builder/scripts/test_tool.py /tmp/tools/multi-action-example.py \
  --regression --spec tool-builder/assets/examples/multi_action_example_spec.json

# 3. Audit the spec (dependency pins, functions, workflow references)
python3 tool-builder/scripts/audit_tool.py --spec \
  tool-builder/assets/examples/multi_action_example_spec.json
```

The shipped `blockchain-rpc-checker` v2 spec
(`assets/examples/blockchain_rpc_checker_v2_spec.json`) is a real-world v2
example: JSON-RPC actions for chain id, latest block, balance, and receipt,
plus `status` and `tx-status` workflows. Its regression tests run against a
live public BSC endpoint (read-only).

## Registry location

`registry.json` and `registry-backups/` are created next to `SKILL.md` on
first registration. Point elsewhere with `--registry <path>`.

## Safety notes

- Generated tools never embed credentials; they read secrets from environment
  variables named in the spec's `auth_env_var` field.
- Destructive or production-affecting tools require explicit user approval
  before execution; security-testing tools require a written scope file.
- All tests in `tests/` run against `127.0.0.1` fixtures only.
