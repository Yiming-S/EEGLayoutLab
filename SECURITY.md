# Security Policy

## Local-First Security Model

EEG Layout Lab binds its local HTTP service to `127.0.0.1`. It chooses a free port by default and accepts an explicit `--port`. Every service start creates fresh launch, session and CSRF tokens. The service refuses cross-origin writes and non-loopback peers. Model package installation and delivery import check SHA-256 digests.

Full details of the local access boundary, workspace file permissions (`0700` / `0600`), and dependency pinning are documented in [docs/security.md](docs/security.md).

## Supported Versions

| Version | Supported |
| --- | --- |
| `0.4.x` | Yes |
| `< 0.4.0` | No (upgrade to `0.4.x`; legacy hosted Node deployments stay pinned at `node-host-freeze`, whose Node host left the repository in 0.4.0) |

## Reporting a Vulnerability

Please **do not** open a public issue for suspected security vulnerabilities (such as loopback authentication bypass, CSRF token leakage, path traversal in coordinate/delivery readers, or archive extraction escapes).

Instead, report vulnerabilities privately through the `Yiming-S/EEGLayoutLab` repository's **GitHub Security Advisories** ("Report a vulnerability" under the Security tab). Include:

1. Affected version or commit hash and operating system (`macOS arm64` or `Linux x86_64`).
2. Minimal reproduction steps or proof-of-concept request/file.
3. Expected vs. observed security boundary behavior.

Reports are acknowledged within 7 days, and a fix and coordinated advisory are prepared before public disclosure.
