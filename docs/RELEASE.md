# v1.0 release checklist

[Release validation report](validation/RC1.md) · Manual replay and live GitHub import passed. The automated invalid URL check needed one retry.

## Candidate 1.0.0-rc.1 · 19 December 2026

- [x] Confirm the Phase 7.5 merge on main at e4e65ea.
- [x] Set the API and frontend versions and prepare [release notes](../CHANGELOG.md).
- [x] Install frontend dependencies in a clean export, build production assets and pass all ten frontend tests. npm blocked the esbuild postinstall script. Vite reported large chunks and ignored library directives.
- [x] Run the backend suite with disposable PostgreSQL databases. All 65 passed with Docker after migrating both test databases.

## Before publishing 1.0.0

- [x] Follow the [quick start](../README.md) with a fresh database and run the [browser checks](validation/PHASE7.md) against the recorded demo.
- [x] Repeat the Docker tests and live Payflow import on a prepared host. Verify patch export leaves the original repository unchanged. Keep human review mandatory.
- [x] Adopt the [MIT License](../LICENSE) for CodeScape. Third-party components retain their own licenses.
- [x] Align API, package, lockfile, README and changelog on 1.0.0.
- [ ] Verify the merged main revision from a fresh checkout before tagging it.

The [previous validation](validation/PHASE7_5.md) covers specific workloads. It does not certify arbitrary Python projects or native Windows Docker mounts. Phase 8 remains deferred.
