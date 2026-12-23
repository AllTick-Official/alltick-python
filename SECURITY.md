# Security Policy

## Supported Versions

Only the latest release in the `0.1.x` series receives security updates.

## Reporting a Vulnerability

**Do not report security vulnerabilities or paste API keys in public GitHub issues.**

Please report security issues privately using GitHub Private Vulnerability Reporting on `AllTick-Official/alltick-python` (Security tab -> Advisories -> Report a vulnerability).

We aim to acknowledge reports within 2 business days and provide a remediation plan or patch as quickly as possible.

## Credential Hygiene

- Always provide your API key via the `ALLTICK_API_KEY` environment variable (or `ALLTICK_API_TOKEN` fallback) or your secret manager.
- Never commit API keys to source control, notebooks, or issue reports.
- WebSocket authentication uses a `wss://` query parameter; this SDK strips credentials from exceptions, `repr()`, and standard log lines, and enforces `follow_redirects=False` on HTTP calls. If you ever suspect a key was exposed, revoke and rotate it immediately in https://alltick.co/dashboard.
