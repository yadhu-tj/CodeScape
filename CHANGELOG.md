# Changelog

## 1.0.0 (unreleased)

This release uses the [MIT License](LICENSE) and brings the work through Phase 7.5 together for local use.

- Import Python repositories and explore function calls in a 3D graph. The [resolution report](docs/validation/PHASE7_5.md) explains confidence levels and remaining gaps. Reimport older snapshots to use the latest analysis.
- Trace possible change impact and run compatible tests in an isolated Docker environment. The [recorded demo](README.md) works without a live sandbox.
- Review generated tests and patch suggestions before exporting changes. Verification covers the tests that ran and cannot establish general correctness.
- Navigate larger graphs with the [rendering improvements](docs/validation/PHASE7_4.md). Software rendering may still fall below 60 FPS.

See the [release checklist](docs/RELEASE.md) for outstanding validation.
