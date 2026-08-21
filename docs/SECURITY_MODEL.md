# Security Model

Turan AI is a local computer operator. Its security model is based on narrow capabilities, explicit feature flags, bounded paths, approval gates, and independent verification.

## Default boundaries

- Control Room binds to `127.0.0.1` by default.
- Remote mode is disabled by default and requires a token when enabled.
- Workspace operations are restricted through path validation.
- Browser targets reject localhost/private address ranges in the internet-agent policy layer.
- Software installation requires approval.
- Critical administrator actions remain user-controlled.
- Unrestricted shell, UAC bypass, security-disable, credential handling, and format/reset flows are blocked by configuration and/or policy layers.

## Self-improvement

Self-improvement is intentionally bounded:

- It only works on source files inside `turan/`.
- Security-critical files are protected from automated modification.
- Dangerous Python/code patterns are rejected.
- Candidate changes are tested in an isolated clone.
- Regression tests must pass before promotion.
- Live code is re-tested after promotion and can be rolled back.

## Evidence before completion

A model response is not sufficient evidence that a UI or system mutation succeeded. Mutating work is expected to produce observable evidence and pass validators/reviewer checks before being reported as complete.

## Operational recommendations

1. Keep remote mode disabled unless it is specifically required.
2. Keep system/package/game/voice/camera features disabled when unused.
3. Review `config/settings.json` before enabling new capabilities.
4. Use a non-administrator Windows account for ordinary testing where possible.
5. Test new releases in a disposable VM or a dedicated test machine before broad use.
6. Review audit logs after new automation workflows.
