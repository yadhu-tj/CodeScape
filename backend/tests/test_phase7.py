import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, update

from backend.config import Settings
from backend.main import create_app
from backend.models import Edge, Node, Patch, Repo, RunEvent
from backend.services.demo import RECORD
from backend.services.ingestion_service import ingest_repository
from backend.services.repository_snapshot import acquire_snapshot, snapshot_content_hash
from backend.services.sandbox_service import run_sandbox, sandbox_image, validate_suite
from backend.services.triage_service import REVIEWED_SNAPSHOT, stage
from backend.utils.seed_demo import seed, token_vector
from backend.utils.triage_controls import controls


class PhaseSevenTests(unittest.TestCase):
    def test_controls_and_offline_vectors(self):
        results = controls()
        self.assertEqual(len(results), 8)
        self.assertEqual(results, {key: key for key in results})
        vector = token_vector("services.auth.verify_signature")
        self.assertEqual(len(vector), 768)
        self.assertEqual(sum(vector), 4)
        self.assertEqual(vector, token_vector("services.auth.verify_signature"))

    @unittest.skipUnless(os.getenv("CODESCAPE_PHASE4_DOCKER_TESTS"), "Needs local sandbox image")
    def test_isolation(self):
        code = b"""
def test_bounds():
    import errno, os, resource, socket
    from pathlib import Path
    assert os.listdir('/sys/class/net') == ['lo']
    with socket.socket() as connection:
        connection.settimeout(1)
        assert connection.connect_ex(('192.0.2.1', 443)) == errno.ENETUNREACH
    try:
        Path('/workspace/repo/probe').touch()
    except OSError as error:
        assert error.errno == errno.EROFS
    else:
        raise AssertionError('writable snapshot')
    for path, size in [('/tmp', 64), ('/workspace/test_run', 16)]:
        fs = os.statvfs(path)
        assert 0 < fs.f_blocks * fs.f_frsize <= size * 1024**2
    assert resource.getrlimit(resource.RLIMIT_FSIZE)[1] == 16777216
    assert resource.getrlimit(resource.RLIMIT_NOFILE)[1] == 256
    limits = Path('/sys/fs/cgroup')
    assert int((limits / 'memory.max').read_text()) == 256 * 1024**2
    assert int((limits / 'pids.max').read_text()) == 64
    quota, period = (limits / 'cpu.max').read_text().split()
    assert int(quota) == int(period)
"""
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            settings = Settings(REPOS_STORAGE_PATH=root / "repos", EPHEMERAL_RUNS_PATH=root / "runs")
            snapshot = acquire_snapshot(None, settings.REPOS_STORAGE_PATH, root, "")
            repo = Repo(local_path=str(snapshot.path), source_sha256=REVIEWED_SNAPSHOT)
            evidence = dict(mode="generated")
            with stage(repo, settings, code, evidence) as (source, assets, _):
                result = run_sandbox(*sandbox_image(settings.SANDBOX_IMAGE_TAG), source, assets,
                                     ["/workspace/authored/test_chaos.py"], 8)
            self.assertTrue(evidence["integrity_ok"])
            self.assertEqual(validate_suite(result, None)[0], "passed", result["output"])
            self.assertEqual(snapshot_content_hash(snapshot.path, settings.REPOS_STORAGE_PATH), REVIEWED_SNAPSHOT)

    @unittest.skipUnless(os.getenv("CODESCAPE_PHASE7_TEST_DATABASE_URL"), "Needs empty migrated test database")
    def test_reseed_replay_and_integrity(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {
            "DATABASE_URL": os.environ["CODESCAPE_PHASE7_TEST_DATABASE_URL"], "REPOS_STORAGE_PATH": tmp,
        }):
            app = create_app(True)
            self.assertIsNone(app.state.settings.GEMINI_API_KEY)
            with TestClient(app) as client:
                database = app.state.database

                async def clear_owned():
                    async with database.sessions.begin() as db:
                        await db.execute(delete(Repo).where(Repo.id.in_(owned)))

                async def check_empty():
                    async with database.sessions() as db:
                        self.assertIsNone(await db.scalar(select(Repo.id).limit(1)), "Use an empty test DB")

                async def reingest():
                    async with database.sessions() as db:
                        return (await ingest_repository(None, db, settings=app.state.settings)).id

                async def check_data(ids):
                    async with database.sessions.begin() as db:
                        self.assertEqual(await db.scalar(select(func.count(RunEvent.id))), ids["events"])
                        self.assertEqual(await db.scalar(select(func.count(Node.embedding)).where(
                            Node.repo_id == ids["repo_id"])), 56)
                        await db.execute(update(Patch).where(Patch.id == ids["patch_id"]).values(unified_diff="changed"))

                call = client.portal.call
                call(check_empty)
                owned = []
                try:
                    def reseed():
                        return call(seed, database, app.state.settings)

                    first = reseed()
                    owned.append(first["repo_id"])
                    self.assertEqual(first, reseed())
                    owned.append(call(reingest))
                    ids = reseed()
                    self.assertEqual(ids["repo_id"], owned[-1])
                    self.assertNotEqual(ids["node_id"], first["node_id"])
                    self.assertEqual(ids["run_id"], first["run_id"])
                    self.assertEqual(ids["patch_id"], first["patch_id"])
                    base = "/api/v1"
                    self.assertEqual(client.post(base + "/repos", json={}).json()["data"]["id"], owned[-1])
                    self.assertEqual(client.post(base + "/repos", json={"source": "other"}).status_code, 409)
                    snapshot_url = f"{base}/repos/{owned[-1]}"
                    self.assertEqual(client.post(snapshot_url + "/refresh").status_code, 409)
                    self.assertEqual(client.get(snapshot_url + "/deletion").status_code, 409)
                    node = f"{base}/nodes/{ids['node_id']}"
                    self.assertTrue(client.get(node).json()["data"]["replay"])
                    self.assertEqual(client.post(node + "/chaos-runs", json={"mode": "generated"}).status_code, 409)
                    run = client.post(node + "/chaos-runs").json()["data"]
                    url = f"{base}/runs/{run['id']}"
                    self.assertEqual(client.get(url).json()["data"]["classification"], "CONFIRMED_DEFECT")
                    cursor = ids["events"] - 2
                    with client.websocket_connect(url + f"/stream?after_seq={cursor}") as stream:
                        self.assertEqual(stream.receive_json()["seq"], cursor + 1)
                        self.assertEqual(stream.receive_json()["payload"]["node_id"], ids["node_id"])
                    draft = client.post(url + "/patch", json={"mode": "reviewed"}).json()["data"]
                    self.assertIsNone(draft["verification_report"])
                    patch_url = f"{base}/patches/{draft['id']}"
                    verified = client.post(patch_url + "/verify").json()["data"]
                    self.assertTrue(verified["replay"])
                    self.assertEqual(verified["verification_report"], RECORD["verification_report"])
                    self.assertEqual(client.get(patch_url + "/export").text, draft["unified_diff"])
                    async def corrupt(statement):
                        async with database.sessions.begin() as db:
                            await db.execute(statement)

                    for mutation in (
                        delete(RunEvent).where(RunEvent.seq == ids["events"]),
                        update(RunEvent).where(RunEvent.seq == 2).values(payload={"line": "changed"}),
                    ):
                        call(corrupt, mutation)
                        self.assertEqual(client.post(node + "/chaos-runs").status_code, 409)
                        self.assertEqual(client.get(url).status_code, 409)
                        with client.websocket_connect(url + "/stream") as stream:
                            self.assertEqual(stream.receive()["code"], 1008)
                        self.assertEqual(ids, reseed())
                    call(check_data, ids)
                    for path in ("/verify", "/export"):
                        method = client.post if path == "/verify" else client.get
                        self.assertEqual(method(patch_url + path).status_code, 409)
                    self.assertEqual(ids, reseed())
                    for mutation in (update(Edge).values(raw_callee_expr="changed"), delete(Edge),
                                     update(Node).values(body_text="changed")):
                        model = Node if mutation.table.name == Node.__tablename__ else Edge
                        call(corrupt, mutation.where(model.repo_id == ids["repo_id"]))
                        repaired = reseed()
                        owned.append(repaired["repo_id"])
                        self.assertNotEqual(ids["repo_id"], repaired["repo_id"])
                        self.assertEqual(ids["run_id"], repaired["run_id"])
                        self.assertEqual(repaired, reseed())
                        ids = repaired
                    call(clear_owned)
                    restored = reseed()
                    owned.append(restored["repo_id"])
                    self.assertNotEqual(restored["run_id"], ids["run_id"])
                    self.assertEqual(restored, reseed())
                finally:
                    call(clear_owned)
