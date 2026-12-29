# Repository testing

When verifying application behavior, read and apply
[the CLI testing skill](.agents/skills/cli-testing/SKILL.md). Prefer the bundled
CLI for runtime checks and use the isolated test environment described there.
Keep browser tests for UI behavior and native tests for Windows integrations.

## Qwen4 workstation

For this three-GPU deployment, see the [tested profiles and tradeoffs](docs/qwen4-performance.md)
and the [CUDA keepalive rollout guide](.agents/skills/update-llama-server-keepalive/SKILL.md).
Check the live configuration before applying any historical settings. Local image
and rollback details, when available, are in the deployment checkout's ignored
`test-results/deployments/` directory.
