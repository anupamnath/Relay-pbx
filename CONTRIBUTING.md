# Contributing to Relay PBX

Welcome! Relay PBX is building an open, understandable communications platform. We welcome bug reports, tests, documentation, accessibility improvements, SIP/WebRTC interoperability results and new code.

## Before you start

- Read [scope](docs/SCOPE.md), [roadmap](ROADMAP.md) and [security policy](SECURITY.md).
- Search existing [issues](https://github.com/anupamnath/Relay-pbx/issues) before opening a duplicate.
- Discuss substantial architecture changes in an issue before investing in a large patch.
- Never attach real caller records, recordings, passwords, SIP digest values, API keys, PATs or production databases.

## Development workflow

1. Fork the repository and clone your fork.
2. Create a focused branch, e.g. `git switch -c fix/queue-timeout`.
3. Set up Linux x86-64 with Python 3.12 or 3.13. Run `bash start.sh --self-test`.
4. Make your change with regression tests. Python tests live in `tests/test_relay.py`; the optional rendered sign-in check is described in [SOURCES.md](docs/SOURCES.md).
5. Run `bash start.sh --self-test` again. For web changes, test desktop and mobile widths and two independent browser profiles. Keep all test calls in an isolated lab.
6. Update the relevant documentation, changelog or roadmap if behavior changes. Never commit `.env`, a data directory, recordings, or runtime binaries other than the intentionally vendored native library.
7. Push your branch to your fork and open a pull request against `main`. Explain the problem, solution, validation and any remaining risks.

## Engineering expectations

- Preserve tenant isolation and enforce authorization on the server for every read/write/control path.
- Prefer small changes with clear interfaces; do not silently enable paid calls, relax authentication, expose listeners or make recording automatic.
- For changes to the native module, include corresponding sources, regenerate the build with the pinned compiler and document the result.
- Use synthetic fixtures and loopback media for tests. Do not make unsolicited external calls.
- Keep dependencies pinned and include their required license notices. Contributions to original project code and documentation are provided under GPL-3.0-only; retain all third-party licensing.

## What to work on

See [ROADMAP.md](ROADMAP.md) for suggested work. New contributors can start with documentation, test cases, mobile accessibility, safe configuration validation or a reproducible interoperability report.

Be kind, be constructive and follow the [Code of Conduct](CODE_OF_CONDUCT.md).
