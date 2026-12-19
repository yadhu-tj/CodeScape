# CodeScape

Explore a Python repository in 3D, trace who calls a function, and see which tests might be affected by a change. CodeScape combines static analysis with isolated test runs and human-reviewed patch proposals.

**v1.0.0** · [MIT License](LICENSE) · [Release notes](CHANGELOG.md) · [User guide](docs/guide.md) · [Documentation](docs/README.md)

## Try the recorded demo

Use Python 3.11 or 3.12, Node.js 24 with npm, and a local PostgreSQL 16 database with pgvector installed. The commands below use Bash from the repository root. The recorded demo runs without Docker, Redis or an AI key.

### 1. Prepare the database

Create an empty database. Copy [backend/.env.example](backend/.env.example) to backend/.env and set DATABASE_URL to your local database. Keep credentials out of Git. See [database setup](docs/guide.md#start-the-backend-api) for extension permissions.

~~~bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
python -m alembic -c backend/alembic.ini upgrade head
python -m backend.utils.seed_demo
CORS_ORIGINS=http://127.0.0.1:5173 python backend/main.py --demo
~~~

### 2. Start the workspace in a second terminal

~~~bash
cd frontend
npm ci
npm run build
node node_modules/vite/bin/vite.js preview --host 127.0.0.1 --port 5173 --strictPort
~~~

Open [the workspace](http://127.0.0.1:5173), search for **verify_signature**, then select **Replay recorded regression**. The bundled Payflow fixture contains a deliberate defect. Replay shows evidence from a previous sandbox run.

## Explore a live repository

Stop the demo API. In the same activated environment, start the live API and keep the frontend running.

~~~bash
CORS_ORIGINS=http://127.0.0.1:5173 python -m uvicorn backend.main:app --port 8000
~~~

Choose **Import GitHub** and enter a public Python repository URL. Select a symbol and simulate its blast radius. Follow [the import guide](docs/guide.md#ingest-and-inspect-a-repository) for snapshot limits and local paths.

- Static imports inspect source without running the project. Confirmed and probable calls contribute to impact paths. Unresolved calls remain visible and can leave gaps.
- [Live sandbox testing](docs/guide.md#run-the-phase-4-workflow) requires a compatible project and a prepared Docker image. The validated environment is Ubuntu on WSL. Native Windows Docker mounts remain unverified.
- Hosted AI features can send redacted source excerpts to the configured provider. Review generated tests and patches before use. Exporting a patch leaves the original source untouched.

## Evidence and development

[Dependency resolution audit](docs/validation/PHASE7_5.md) · [Rendering benchmarks](docs/validation/PHASE7_4.md) · [Architecture decisions](docs/DECISION_LOG.md) · [Contributing](CONTRIBUTING.md)
