import asyncio
import hashlib
import importlib.util
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock, patch

if importlib.util.find_spec("tree_sitter_python") is None:
    raise unittest.SkipTest("Phase 2 tests require the backend dependencies.")

from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, update
from tree_sitter import Parser

from backend.main import create_app
from backend.models import Edge, Node, Patch, Repo
from backend.services import repository_snapshot
from backend.services.checkout_demo_service import CONTRACT
from backend.services.python_graph import LANGUAGE, PythonGraph, analyze_snapshot
from backend.services.repository_snapshot import RepositoryInputError, SHOWCASE, acquire_snapshot


def parse(sources: dict[str, str]) -> PythonGraph:
    graph = PythonGraph()
    parser = Parser(LANGUAGE)
    for relative, source in sources.items():
        graph.add_file(relative, source.encode(), parser)
    graph.collect_symbols()
    graph.resolve_references()
    return graph


def edges(graph: PythonGraph):
    return {
        (graph.symbols[edge.source].qualified_name, edge.expression): (
            graph.symbols[edge.destination].qualified_name if edge.destination is not None else None,
            edge.confidence,
        )
        for edge in graph.references if edge.kind == "calls"
    }


class ParserTests(unittest.TestCase):
    def test_showcase_matches_manifest(self):
        manifest = json.loads((SHOWCASE.parent / "ground_truth.json").read_text(encoding="utf-8"))
        graph = analyze_snapshot(SHOWCASE)
        graph.resolve_references()
        self.assertEqual(sum(symbol.kind == "file" for symbol in graph.symbols), manifest["python_files"])
        self.assertEqual(
            sorted(symbol.qualified_name for symbol in graph.symbols if symbol.kind == "function"),
            sorted(manifest["function_symbols"]),
        )
        self.assertEqual(
            {symbol.qualified_name: symbol.route_path for symbol in graph.symbols if symbol.route_path is not None},
            {route["symbol"]: route["path"] for route in manifest["route_entrypoints"]},
        )
        calls = edges(graph)
        for site in manifest["selected_call_sites"]:
            self.assertEqual(calls[site["source_symbol"], site["expression"]],
                             (site["target_symbol"], site["confidence"]))
        self.assertTrue(all(edge.line > 0 for edge in graph.references))

    def test_complexity_constructs_and_nested_scope(self):
        sources = {
            "branch": "if x: pass\n    elif y: pass\n    else: pass",
            "loops": "for x in xs: pass\n    async for x in xs: pass\n    while x: pass",
            "handlers": "try: pass\n    except ValueError: pass\n    except TypeError: pass",
            "boolean": "return (a and b and c) or d",
            "ternary": "return a if b else c",
            "comprehension": "return [x for x in xs if x if y]",
            "match_subject": "match x:\n        case 1: pass\n        case _: pass",
            "nested": "def inner():\n        if x: pass",
        }
        graph = parse({
            "example.py": "\n".join(f"async def {name}():\n    {body}\n" for name, body in sources.items())
        })
        self.assertEqual(
            {symbol.qualified_name.removeprefix("example."): symbol.complexity
             for symbol in graph.symbols if symbol.kind == "function"},
            {"branch": 3, "loops": 4, "handlers": 3, "boolean": 4, "ternary": 2, "comprehension": 3,
             "match_subject": 1, "nested": 1, "nested.inner": 2},
        )

    def test_constructor_method_requires_a_visible_class(self):
        graph = parse({"example.py": """
class Directory:
    def lookup(self): pass
def factory(): return Directory()
def direct(): Directory().lookup()
def indirect(): factory().lookup()
def shadow(Directory): Directory().lookup()
"""})
        calls = edges(graph)
        self.assertEqual(calls["example.direct", "Directory().lookup()"],
                         ("example.Directory.lookup", "probable"))
        self.assertEqual(calls["example.direct", "Directory()"], ("example.Directory", "confirmed"))
        self.assertEqual(calls["example.indirect", "factory().lookup()"], ("example.Directory.lookup", "probable"))
        self.assertEqual(calls["example.shadow", "Directory().lookup()"], (None, "unresolved"))

    def test_parameter_fields_and_factory_receivers(self):
        graph = parse({
            "lib.py": """
class Base:
    def fetch(self): pass
class Client(Base): pass
def make(): return Client()
def typed() -> Client:
    obj = Client()
    return obj
""",
            "app.py": """
from lib import Client as C, make, typed
class Service:
    def __init__(self, injected: C):
        self.client = injected
        self.local = C()
        self.other = make()
    def run(self):
        self.client.status = 1
        self.client.fetch()
        self.local.fetch()
        self.other.fetch()
def run(client: "C", fallback: C = None):
    client.fetch()
    fallback.fetch()
    typed().fetch()
    result = make()
    result.fetch()
"""})
        calls = edges(graph)
        for receiver in ("self.client", "self.local", "self.other", "client", "fallback", "typed()", "result"):
            source = "app.Service.run" if receiver.startswith("self.") else "app.run"
            self.assertEqual(calls[source, receiver + ".fetch()"], ("lib.Base.fetch", "probable"))
        self.assertEqual(calls["app.run", "typed()"], ("lib.typed", "confirmed"))

    def test_method_factory_and_local_return_without_annotation(self):
        calls = edges(parse({"app.py": """
class Client:
    def fetch(self): pass
class Service:
    def make(self):
        instance = Client()
        return instance
    def run(self):
        client = self.make()
        client.fetch()
        self.make().fetch()
"""}))
        for expr in ("client.fetch()", "self.make().fetch()"):
            self.assertEqual(calls["app.Service.run", expr], ("app.Client.fetch", "probable"))

    def test_ambiguous_fields_annotations_and_returns(self):
        calls = edges(parse({"app.py": """
class Client:
    def fetch(self): pass
class Other:
    def fetch(self): pass
class Service:
    def __init__(self, flag):
        self.local.fetch()
        self.local = Client()
        if flag: self.conditional = Client()
        self.other = Client()
        self.replaced = Client()
    def change(self):
        self.other = Other()
        self.replaced.fetch = replacement
    def run(self):
        self.conditional.fetch()
        self.replaced.fetch()
        self.other.fetch()
def mixed(flag):
    if flag: return Client()
    return Other()
def inconsistent() -> Client:
    obj = Other()
    return obj
def partial(flag):
    if flag: return Client()
async def later() -> Client: return Client()
def stream() -> Client: yield Client()
def run(arg: Client, many: list[Client], choice: Client | Other, *args: Client):
    arg = Other()
    arg.fetch()
    many.fetch()
    choice.fetch()
    args.fetch()
    mixed(True).fetch()
    inconsistent().fetch()
    partial(True).fetch()
    later().fetch()
    stream().fetch()
"""}))
        unknown = [target for (_, expr), target in calls.items() if expr.endswith(".fetch()")]
        self.assertEqual(unknown, [(None, "unresolved")] * 13)

    def test_instance_assignment_uses_import_alias_and_inherited_method(self):
        calls = edges(parse({
            "lib.py": "class Base:\n    def save(self): pass\nclass Report(Base): pass\n",
            "client.py": """
from lib import Report as Document
import lib as models
def export(ok):
    doc: Document = Document()
    if ok:
        doc.save()
    if ok:
        other = models.Report()
        other.save()
"""}))
        for expression in ("doc.save()", "other.save()"):
            self.assertEqual(calls["client.export", expression], ("lib.Base.save", "probable"))
        self.assertEqual(calls["client.export", "Document()"], ("lib.Report", "confirmed"))

    def test_instance_assignment_rejects_ambiguous_or_mutated_receivers(self):
        cases = [
            "doc.save(); doc = Report()",
            "if flag: doc = Report()\n    doc.save()",
            "doc = Report(); doc = factory(); doc.save()",
            "doc = factory(); doc.save()",
            "doc = Report(); doc.save = replacement; doc.save()",
            "doc = Report(); del doc; doc.save()",
            "doc = Report(); [doc.save() for doc in items]",
            "doc = Report(); action = lambda doc: doc.save()",
            "doc = Report(); Report.save = replacement; doc.save()",
            "doc = Report(); alias = doc; alias.save()",
        ]
        for body in cases:
            with self.subTest(body=body):
                source = "class Report:\n    def save(self): pass\ndef factory(): return unknown()\n"
                calls = edges(parse({"a.py": source + "def run():\n    " + body + "\n"}))
                expression = "alias.save()" if "alias =" in body else "doc.save()"
                self.assertEqual(calls["a.run", expression], (None, "unresolved"))

    def test_relative_aliases_shadowing_inheritance_and_dynamic_calls(self):
        graph = parse({
            "package/base.py": "def work(): pass\nclass Base:\n    def check(self): pass\n",
            "package/deep/other.py": "def work(): pass\n",
            "package/deep/task.py": (
                "from ..base import Base, work as run\n"
                "from . import other as alias\n"
                "from external import missing\n"
                "class Task(Base):\n"
                "    def handle(self):\n"
                "        return self.check()\n"
                "def call():\n"
                "    run()\n"
                "    alias.work()\n"
                "    missing()\n"
                "    task_registry[0]()\n"
                "    getattr(alias, 'work')()\n"
                "def shadow(run):\n"
                "    run()\n"
                "def comp():\n"
                "    return [run() for run in run()]\n"
                "def local():\n"
                "    from ..base import work as run_local\n"
                "    run_local()\n"
                "def guessed(receiver):\n"
                "    receiver.check()\n"
            ),
        })
        calls = edges(graph)
        label = "package.deep.task"
        self.assertEqual(calls[f"{label}.call", "run()"], ("package.base.work", "confirmed"))
        self.assertEqual(calls[f"{label}.call", "alias.work()"], ("package.deep.other.work", "confirmed"))
        self.assertEqual(calls[f"{label}.local", "run_local()"], ("package.base.work", "confirmed"))
        self.assertEqual(calls[f"{label}.Task.handle", "self.check()"], ("package.base.Base.check", "probable"))
        self.assertEqual(calls[f"{label}.guessed", "receiver.check()"], (None, "unresolved"))
        self.assertEqual(calls[f"{label}.shadow", "run()"], (None, "unresolved"))
        for expression in ("missing()", "task_registry[0]()", "getattr(alias, 'work')()"):
            self.assertEqual(calls[f"{label}.call", expression], (None, "unresolved"))
        self.assertEqual(
            {edge.confidence for edge in graph.references
             if graph.symbols[edge.source].qualified_name == f"{label}.comp" and edge.expression == "run()"},
            {"confirmed", "unresolved"},
        )
        inheritance = [edge for edge in graph.references if edge.kind == "inherits"]
        self.assertEqual(len(inheritance), 1)
        self.assertEqual(graph.symbols[inheritance[0].destination].qualified_name, "package.base.Base")

    def test_decorated_symbol_preserves_exact_span(self):
        source = '# first\n@router.get(path="/item")\nasync def route(x: int = 2) -> str:\n    """Doc."""\n    return str(x)\n'
        graph = parse({"api.py": source})
        symbol = graph.symbols[1]
        self.assertEqual((symbol.start_line, symbol.end_line), (2, 5))
        self.assertEqual(symbol.signature, "async def route(x: int = 2) -> str:")
        self.assertEqual(symbol.docstring, "Doc.")
        self.assertEqual(symbol.body_text, source.split("\n", 1)[1].rstrip("\n"))
        self.assertEqual(symbol.route_path, "/item")

    def test_function_locals_do_not_become_attributes_or_bind_early(self):
        graph = parse({
            "helpers.py": "def run(): pass\n",
            "main.py": (
                "def outer():\n"
                "    run()\n"
                "    from helpers import run\n"
                "    run()\n"
                "    def inner(): pass\n"
                "outer.inner()\n"
            ),
        })
        self.assertEqual(edges(graph)["main", "outer.inner()"], (None, "unresolved"))
        self.assertEqual(
            [(edge.line, edge.confidence) for edge in graph.references if edge.expression == "run()"],
            [(2, "unresolved"), (4, "confirmed")],
        )

    def test_dotted_imports_expose_only_loaded_submodules(self):
        graph = parse({
            "pkg/__init__.py": "from . import exported\n",
            "pkg/a.py": "def run(): pass\n",
            "pkg/b.py": "def run(): pass\n",
            "pkg/exported.py": "def run(): pass\n",
            "main.py": (
                "import pkg.a\n"
                "pkg.a.run()\n"
                "pkg.b.run()\n"
                "pkg.exported.run()\n"
                "import pkg.b\n"
                "pkg.b.run()\n"
            ),
            "aliased.py": "import pkg as alias\nalias.a.run()\nalias.exported.run()\n",
        })
        self.assertEqual(
            [(graph.symbols[edge.source].file_path, edge.line, edge.confidence)
             for edge in graph.references if edge.kind == "calls"],
            [("main.py", 2, "confirmed"), ("main.py", 3, "unresolved"),
             ("main.py", 4, "confirmed"), ("main.py", 6, "confirmed"),
             ("aliased.py", 2, "unresolved"), ("aliased.py", 3, "confirmed")],
        )

    def test_ambiguous_module_and_package_member_stays_unresolved(self):
        graph = parse({
            "pkg/__init__.py": "def worker(): pass\n",
            "pkg/worker.py": "def run(): pass\n",
            "main.py": "from pkg import worker\nworker()\nworker.run()\n",
        })
        calls = edges(graph)
        self.assertEqual(calls["main", "worker()"], (None, "unresolved"))
        self.assertEqual(calls["main", "worker.run()"], (None, "unresolved"))

    def test_module_shadowing_blocks_imports_through_namespace_directory(self):
        for package_file, confidence in (
            ("pkg.py", "unresolved"), ("pkg/__init__.py", "confirmed"), (None, "confirmed"),
        ):
            with self.subTest(package_file=package_file):
                sources = {
                    "pkg/sub.py": "def run(): pass\n",
                    "direct.py": "import pkg.sub\npkg.sub.run()\n",
                    "aliased.py": "import pkg.sub as sub\nsub.run()\n",
                    "from_member.py": "from pkg.sub import run\nrun()\n",
                    "from_module.py": "from pkg import sub\nsub.run()\n",
                }
                if package_file:
                    sources[package_file] = "pass\n"
                graph = parse(sources)
                target = "pkg.sub.run" if confidence == "confirmed" else None
                self.assertEqual(edges(graph), {
                    ("direct", "pkg.sub.run()"): (target, confidence),
                    ("aliased", "sub.run()"): (target, confidence),
                    ("from_member", "run()"): (target, confidence),
                    ("from_module", "sub.run()"): (target, confidence),
                })
                imports = [edge for edge in graph.references if edge.kind == "imports"]
                self.assertEqual(len(imports), 4)
                self.assertTrue(all(edge.confidence == confidence for edge in imports))

    def test_attribute_writes_invalidate_the_original_target_through_import_aliases(self):
        graph = parse({
            "helpers.py": "def run(): pass\ndef intact(): pass\n",
            "main.py": (
                "import helpers\n"
                "import helpers as alias\n"
                "from helpers import run as saved\n"
                "def replacement(): pass\n"
                "helpers.run()\n"
                "helpers.run = replacement\n"
                "helpers.run()\n"
                "alias.run()\n"
                "alias.intact()\n"
                "del alias.intact\n"
                "helpers.intact()\n"
                "saved()\n"
                "from helpers import run as saved\n"
                "saved()\n"
            ),
        })
        calls = [
            (edge.line, graph.symbols[edge.destination].qualified_name if edge.destination is not None else None,
             edge.confidence)
            for edge in graph.references if edge.kind == "calls"
        ]
        self.assertEqual(calls, [
            (5, "helpers.run", "confirmed"), (7, None, "unresolved"),
            (8, None, "unresolved"), (9, "helpers.intact", "confirmed"), (11, None, "unresolved"),
            (12, "helpers.run", "confirmed"), (14, None, "unresolved"),
        ])

    def test_multiple_inheritance_follows_python_method_resolution_order(self):
        graph = parse({
            "example.py": (
                "from external import Unknown\n"
                "class Root(object):\n"
                "    def run(self): pass\n"
                "class Left(Root): pass\n"
                "class Right:\n"
                "    def run(self): pass\n"
                "class Child(Left, Right):\n"
                "    def call(self): return self.run()\n"
                "class Reverse(Right, Left):\n"
                "    def call(self): return self.run()\n"
                "class Partial(Unknown, Left):\n"
                "    def call(self): return self.run()\n"
            ),
        })
        self.assertEqual(edges(graph), {
            ("example.Child.call", "self.run()"): ("example.Root.run", "probable"),
            ("example.Reverse.call", "self.run()"): ("example.Right.run", "probable"),
            ("example.Partial.call", "self.run()"): (None, "unresolved"),
        })

    def test_src_fallback_respects_root_packages_and_stdlib(self):
        sources = {"src/pkg/mod.py": "def run(): pass", "src/json.py": "def loads(): pass",
                   "app.py": "from pkg.mod import run\nimport json\nrun()\njson.loads()"}
        calls = edges(parse(sources))
        self.assertEqual(calls["app", "run()"], ("src.pkg.mod.run", "probable"))
        self.assertEqual(calls["app", "json.loads()"], (None, "unresolved"))
        sources["pkg/mod.py"] = "def run(): pass"
        self.assertEqual(edges(parse(sources))["app", "run()"], ("pkg.mod.run", "confirmed"))

    def test_nested_fields_closures_and_inherited_prefix(self):
        calls = edges(parse({"app.py": """
class Base(External):
    def run(self): pass
class Worker(Base): pass
class Session:
    def __init__(self): self.worker = Worker()
class App:
    def __init__(self): self.session = Session()
    def dispatch(self):
        def inner(): self.session.worker.run()
        def shadow(self): self.session.worker.run()
    def override(self):
        local = Session()
        local.worker.run = other
        local.worker.run()
"""}))
        self.assertEqual(calls["app.App.dispatch.inner", "self.session.worker.run()"], ("app.Base.run", "probable"))
        self.assertEqual(calls["app.App.dispatch.shadow", "self.session.worker.run()"], (None, "unresolved"))
        self.assertEqual(calls["app.App.override", "local.worker.run()"], (None, "unresolved"))

    def test_loop_element_scope_and_chained_method_results(self):
        calls = edges(parse({"app.py": """
class Item:
    def run(self): pass
class Source:
    def create(self): return Item()
def make(): return Source()
def use(items: list[Item]):
    for item in items:
        item.run()
    item.after()
    make().create().run()
    result = make().create()
    result.run()
def after(items: list[Item]):
    for item in items: pass
    item.run()
def rebound(items: list[Item]):
    for item in items:
        item = other()
        item.run()
"""}))
        for expr in ("item.run()", "make().create().run()", "result.run()"):
            self.assertEqual(calls["app.use", expr], ("app.Item.run", "probable"))
        for name in ("after", "rebound"):
            self.assertEqual(calls["app." + name, "item.run()"], (None, "unresolved"))

    def test_nullable_factory_and_fluent_reassignment(self):
        graph = parse({"app.py": """
class Cursor:
    def limit(self): return self
    def replace(self): return other
    def fetch(self): pass
class Connection:
    def execute(self, flag) -> Cursor | None:
        if flag: return Cursor()
        return None
def good(conn: Connection):
    cur = conn.execute(True)
    cur = cur.limit()
    cur.fetch()
def bad(conn: Connection):
    cur = conn.execute(True)
    cur = cur.replace()
    cur.fetch()
"""})
        calls = edges(graph)
        self.assertEqual(calls["app.good", "cur.limit()"], ("app.Cursor.limit", "probable"))
        self.assertEqual(calls["app.good", "cur.fetch()"], ("app.Cursor.fetch", "probable"))
        self.assertEqual(calls["app.bad", "cur.fetch()"], (None, "unresolved"))

    def test_conflicting_receiver_evidence_blocks_inference(self):
        calls = edges(parse({"app.py": """
class API:
    def send(self): pass
class Session:
    def __init__(self): self.api = API()
    @classmethod
    def wrong(cls): cls.api.send()
class Manager:
    def __init__(self): self.session = Session()
    def replace(self): self.session.api.send = other
    def test(self): self.session.api.send()
def bad() -> API:
    value = 42
    return value
def run(): bad().send()
"""}))
        for name, expr in [("Session.wrong", "cls.api.send()"),
                           ("Manager.test", "self.session.api.send()"), ("run", "bad().send()")]:
            self.assertEqual(calls["app." + name, expr], (None, "unresolved"))

    def test_framework_injection_requires_unique_app(self):
        source = """
from cliff.app import App
from cliff.command import Command
class Client:
    def save(self): pass
class Console(App):
    def __init__(self): self.client = None
    def prepare_to_run_command(self, command):
        if not self.client: self.client = Client()
class Write(Command):
    def run(self): self.app.client.save()
"""
        key = ("app.Write.run", "self.app.client.save()")
        self.assertEqual(edges(parse({"app.py": source}))[key], ("app.Client.save", "probable"))
        self.assertEqual(edges(parse({"app.py": source + "class Second(App): pass\n"}))[key], (None, "unresolved"))

    def test_explicit_static_import_root_keeps_snapshot_paths(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            for path, body in {
                "src/pkg/auth.py": "def verify(): pass",
                "src/pkg/service.py": "from pkg.auth import verify\nverify()",
                "pkg/auth.py": "def verify(): pass",
                "tests/test_service.py": "from pkg.auth import verify\nverify()",
            }.items():
                file = root / path
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text(body, encoding="utf-8")
            graph = analyze_snapshot(root, "src")
            with self.assertRaisesRegex(RepositoryInputError, "repository-relative"):
                analyze_snapshot(root, "../src")
            with self.assertRaisesRegex(RepositoryInputError, "does not exist"):
                analyze_snapshot(root, "missing")
        graph.resolve_references()
        targets = {
            graph.symbols[edge.source].file_path: graph.symbols[edge.destination].file_path
            for edge in graph.references if edge.kind == "calls" and edge.destination is not None
        }
        self.assertEqual(targets, {
            "src/pkg/service.py": "src/pkg/auth.py",
            "tests/test_service.py": "src/pkg/auth.py",
        })
        self.assertIn("pkg.auth.verify", {symbol.qualified_name for symbol in graph.symbols
                                          if symbol.file_path == "src/pkg/auth.py"})


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.storage = self.root / "storage"
        self.source = self.root / "input"
        self.source.mkdir()
        (self.source / "app.py").write_bytes(b"def hello(): pass\r\n")

    def acquire(self, source="input"):
        return acquire_snapshot(source, self.storage, self.root, "github.com")

    def test_snapshot_filters_and_hashes_exact_bytes(self):
        (self.source / ".env.local").write_text("ignored", encoding="utf-8")
        (self.source / "secret.key").write_text("ignored", encoding="utf-8")
        (self.source / "__pycache__").mkdir()
        (self.source / "__pycache__" / "ignored.py").touch()
        first = self.acquire()
        second = self.acquire()
        self.assertNotEqual(first.path, second.path)
        self.assertEqual(first.source_sha256, second.source_sha256)
        original = b"def hello(): pass\r\n"
        expected = hashlib.sha256(b"\0\0\0\x06app.py" + len(original).to_bytes(8, "big") + original)
        self.assertEqual(first.source_sha256, expected.hexdigest())
        self.assertEqual([file.name for file in first.path.iterdir()], ["app.py"])
        self.assertEqual((first.path / "app.py").read_bytes(), original)
        (self.source / "app.py").write_bytes(b"def changed(): pass\n")
        self.assertNotEqual(first.source_sha256, self.acquire().source_sha256)
        self.assertEqual((first.path / "app.py").read_bytes(), original)

    def test_rejects_traversal_and_unsafe_clone_before_acquisition(self):
        for source in ("input/../input", str(self.root.parent), "file:///temp/test",
                       "https://user:token@github.com/owner/repo", "https://github.com/owner/../repo",
                       "https://github.com.evil.invalid/owner/repo"):
            with self.subTest(source=source), self.assertRaises(RepositoryInputError):
                self.acquire(source)
        self.assertFalse(self.storage.exists())

    def test_interrupted_clone_discards_partial_files_and_allows_retry(self):
        def interrupted(_url, path):
            path.mkdir()
            (path / "partial.py").touch()
            raise ConnectionResetError

        with patch.object(repository_snapshot, "_clone", side_effect=interrupted):
            with self.assertRaises(RepositoryInputError):
                self.acquire("https://github.com/example/project")
        self.assertEqual(list(self.storage.iterdir()), [])
        self.assertTrue((self.acquire().path / "app.py").exists())

    def test_rejects_large_snapshot_and_cleans_up(self):
        with patch.object(repository_snapshot, "MAX_FILE_BYTES", 5):
            with self.assertRaisesRegex(RepositoryInputError, "limit"):
                self.acquire()
        self.assertEqual(list(self.storage.iterdir()), [])

    def test_rejects_included_symlink(self):
        try:
            (self.source / "alias.py").symlink_to(self.source / "app.py")
        except OSError:
            self.skipTest("Symlink creation is unavailable.")
        with self.assertRaisesRegex(RepositoryInputError, "link"):
            self.acquire()
        self.assertEqual(list(self.storage.iterdir()), [])


@unittest.skipUnless(os.environ.get("CODESCAPE_PHASE2_TEST_DATABASE_URL"), "Requires a migrated PostgreSQL test database.")
class RepositoryAPITests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        settings = patch.dict(os.environ, {
            "DATABASE_URL": os.environ["CODESCAPE_PHASE2_TEST_DATABASE_URL"],
            "REPOS_STORAGE_PATH": str(Path(temporary.name) / "snapshots"),
            "REPOS_IMPORT_ROOT": temporary.name,
            "EPHEMERAL_RUNS_PATH": str(Path(temporary.name) / "runs"),
            "AI_PROVIDER": "gemini",
            "GEMINI_API_KEY": "unit-test-placeholder",
        })
        self.addCleanup(settings.stop)
        settings.start()
        self.app = create_app(demo_mode=False)
        client = TestClient(self.app)
        self.client = client.__enter__()
        self.addCleanup(client.__exit__, None, None, None)
        self.repo_ids = []
        self.addCleanup(self.client.portal.call, self.delete_repos)

    async def delete_repos(self):
        if self.repo_ids:
            async with self.app.state.database.sessions.begin() as db:
                await db.execute(delete(Repo).where(Repo.id.in_(self.repo_ids)))

    async def stored_embeddings(self, repo_id: int) -> int:
        async with self.app.state.database.sessions() as db:
            return await db.scalar(select(func.count(Node.embedding)).where(Node.repo_id == repo_id))

    def post_repo(self, payload=None):
        response = self.client.post("/api/v1/repos", json=payload)
        self.assertEqual(response.status_code, 201, response.text)
        repo = response.json()["data"]
        self.repo_ids.append(repo["id"])
        return repo

    def test_deletion_guardrails(self):
        from backend.models import ChaosRun

        repo = self.post_repo()
        endpoint = f"/api/v1/repos/{repo['id']}"
        preview = self.client.get(endpoint + "/deletion").json()["data"]
        node = self.client.get(endpoint + "/graph").json()["data"]["nodes"][0]

        async def add_run():
            async with self.app.state.database.sessions.begin() as db:
                db.add(ChaosRun(repo_id=repo["id"], node_id=node["id"], status="running"))

        async def change_run(status, seed_key):
            async with self.app.state.database.sessions.begin() as db:
                await db.execute(update(ChaosRun).where(ChaosRun.repo_id == repo["id"]).values(status=status, seed_key=seed_key))

        self.client.portal.call(add_run)
        self.assertEqual(self.client.get(endpoint + "/deletion").status_code, 409)
        self.client.portal.call(change_run, "completed", "protected-demo")
        self.assertEqual(self.client.get(endpoint + "/deletion").status_code, 409)
        self.client.portal.call(change_run, "completed", None)
        self.assertEqual(self.client.request("DELETE", endpoint, json=preview).status_code, 409)
        self.assertEqual(self.client.get(endpoint + "/graph").status_code, 200)

    def test_snapshot_lifecycle(self):
        from concurrent.futures import ThreadPoolExecutor
        from backend.routes.repos import resume_cleanup

        settings = self.app.state.settings
        project = settings.REPOS_IMPORT_ROOT / "local"
        (project / "src").mkdir(parents=True)
        source = project / "src" / "example.py"
        source.write_text("x = 1")
        with ThreadPoolExecutor(2) as pool:
            first, second = pool.map(self.post_repo, [{"source": "local"}] * 2)
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(len(list(settings.REPOS_STORAGE_PATH.iterdir())), 1)
        rooted = self.post_repo({"source": "local", "import_root": "src"})
        self.assertNotEqual(rooted["id"], first["id"])
        endpoint = f"/api/v1/repos/{first['id']}"
        refreshed = self.client.post(endpoint + "/refresh").json()["data"]
        self.repo_ids.append(refreshed["id"])
        self.assertNotEqual(refreshed["id"], first["id"])
        self.assertEqual(self.post_repo({"source": "local"})["id"], refreshed["id"])
        with patch("backend.services.ingestion_service.ANALYSIS_VERSION", "next"):
            self.assertNotEqual(self.post_repo({"source": "local"})["id"], refreshed["id"])
        source.write_text("x = 2")
        self.assertNotEqual(self.post_repo({"source": "local"})["id"], refreshed["id"])
        preview = self.client.get(endpoint + "/deletion").json()["data"]
        self.assertEqual(self.client.request("DELETE", endpoint, json={"confirmation": "0"*64}).status_code, 409)
        with patch("backend.routes.repos.discard_snapshot", side_effect=OSError):
            result = self.client.request("DELETE", endpoint, json=preview)
            self.assertTrue(result.json()["data"]["cleanup_pending"])
        self.assertEqual(self.client.get(endpoint + "/graph").status_code, 404)
        self.client.portal.call(resume_cleanup, self.app.state.database, settings.REPOS_STORAGE_PATH)
        self.assertEqual(len(list(settings.REPOS_STORAGE_PATH.iterdir())), 4)
        self.assertEqual(source.read_text(), "x = 2")

    def test_showcase_graph_roundtrip_and_local_search(self):
        repo = self.post_repo()
        self.assertEqual(len(repo["source_sha256"]), 64)
        self.assertEqual(repo["embedding_status"], "disabled")
        self.assertIn(repo, self.client.get("/api/v1/repos").json()["data"])
        graph = self.client.get(f"/api/v1/repos/{repo['id']}/graph").json()["data"]
        self.assertEqual(graph["summary"]["nodes_by_kind"], {"file": 18, "class": 2, "function": 54})
        self.assertEqual(graph["summary"]["route_count"], 11)
        self.assertEqual(set(graph["summary"]["calls_by_confidence"]), {"confirmed", "probable", "unresolved"})
        self.assertTrue(all("embedding" not in node for node in graph["nodes"]))
        search = self.client.post(f"/api/v1/repos/{repo['id']}/search", json={"query": "verify_signature"})
        self.assertEqual(search.json()["data"]["search_mode"], "lexical_fallback")
        self.assertEqual(search.json()["data"]["anchor_node"]["qualified_name"], "services.auth.verify_signature")
        self.assertEqual(self.client.get("/api/v1/repos/0/graph").status_code, 404)
        self.assertEqual(self.client.post("/api/v1/repos", json={"source": "../outside"}).status_code, 400)

    def test_search_replay_is_snapshot_scoped_and_provider_free(self):
        repo = self.post_repo()
        endpoint = f"/api/v1/repos/{repo['id']}/search"
        query = "Where is webhook signature verification implemented?"
        with patch("backend.services.graph_rag_service.GeminiProvider") as provider:
            replay = self.client.post(endpoint, json={"query": query, "mode": "replay"})
            with patch.object(self.app.state.settings, "DEMO_MODE", True):
                demo = self.client.post(endpoint, json={"query": query, "mode": "live_semantic"})
            unmatched = self.client.post(endpoint, json={"query": "xyznotpresent", "mode": "replay"})
            provider.assert_not_called()
        self.assertEqual(replay.status_code, 200, replay.text)
        self.assertEqual(demo.json(), replay.json())
        data = replay.json()["data"]
        self.assertEqual(data["search_mode"], "replay")
        self.assertEqual(data["anchor_node"]["qualified_name"], "services.auth.verify_signature")
        self.assertIn("services.webhook_listener.handle_webhook", {row["qualified_name"] for row in data["callers"]})
        self.assertIsNone(data["ai_summary"])
        self.assertEqual(unmatched.json()["data"]["search_mode"], "lexical_fallback")
        self.assertIsNone(unmatched.json()["data"]["anchor_node"])
        self.assertEqual(self.client.post(endpoint, json={"query": "  "}).status_code, 400)
        self.assertEqual(self.client.post(endpoint, json={"query": "test", "mode": "invalid"}).status_code, 422)

        fixture = self.app.state.settings.REPOS_IMPORT_ROOT / "other"
        fixture.mkdir()
        (fixture / "tool.py").write_text("def example():\n    return 'bodyneedle'\n", encoding="utf-8")
        (fixture / "core.py").write_text(
            "def core_commands(): pass\nclass Command: pass\n", encoding="utf-8")
        other = self.post_repo({"source": "other"})
        url = f"/api/v1/repos/{other['id']}/search"
        exact = self.client.post(url, json={"query": "core.Command", "mode": "lexical_fallback"})
        self.assertEqual(exact.json()["data"]["anchor_node"]["qualified_name"], "core.Command")
        wrong_snapshot = self.client.post(url, json={"query": query, "mode": "replay"}).json()["data"]
        self.assertEqual(wrong_snapshot["search_mode"], "lexical_fallback")
        body_only = self.client.post(url, json={"query": "bodyneedle"}).json()["data"]
        self.assertEqual(body_only["anchor_node"]["qualified_name"], "tool.example")

    def test_semantic_search_preserves_anchor_when_summary_fails(self):
        repo = self.post_repo()
        other = self.post_repo({"refresh": True})
        query_vector = [1.0] + [0.0] * 767
        selected = [0.8, 0.6] + [0.0] * 766
        unrelated = [0.0, 1.0] + [0.0] * 766
        model = self.app.state.settings.GEMINI_EMBEDDING_MODEL

        async def seed_vectors():
            async with self.app.state.database.sessions.begin() as db:
                await db.execute(update(Repo).where(Repo.id.in_([repo["id"], other["id"]])).values(
                    embedding_status="ready", embedding_model=model,
                ))
                for repo_id, name, vector in (
                    (repo["id"], "services.auth.verify_signature", selected),
                    (repo["id"], "services.checkout.checkout_total", unrelated),
                    (other["id"], "services.checkout.checkout_total", query_vector),
                ):
                    await db.execute(update(Node).where(
                        Node.repo_id == repo_id, Node.qualified_name == name,
                    ).values(embedding=vector))

        self.client.portal.call(seed_vectors)
        endpoint = f"/api/v1/repos/{repo['id']}/search"
        payload = {"query": "checkout_total", "mode": "live_semantic"}
        ai = AsyncMock()
        ai.embed_texts.return_value = [query_vector]
        ai.summarize_graph_context.side_effect = TimeoutError
        with patch("backend.services.graph_rag_service.GeminiProvider", return_value=ai) as provider:
            response = self.client.post(endpoint, json=payload)
            self.assertEqual(response.status_code, 200, response.text)
            matched = response.json()["data"]
            self.assertEqual(matched["search_mode"], "live_semantic")
            self.assertEqual(matched["anchor_node"]["qualified_name"], "services.auth.verify_signature")
            self.assertAlmostEqual(matched["anchor_node"]["cosine_distance"], 0.2)
            self.assertEqual(matched["secondary_matches"], [])
            self.assertIsNone(matched["ai_summary"])
            ai.close.assert_awaited_once()
            ai.summarize_graph_context.side_effect = None
            ai.summarize_graph_context.return_value = "Context summary"
            self.assertEqual(self.client.post(endpoint, json=payload).json()["data"]["ai_summary"], "Context summary")
            ai.embed_texts.return_value = [[1.0]]
            self.assertEqual(self.client.post(endpoint, json=payload).json()["data"]["search_mode"], "lexical_fallback")
            ai.embed_texts.return_value = [[-1.0] + [0.0] * 767]
            self.assertEqual(self.client.post(endpoint, json=payload).json()["data"]["search_mode"], "lexical_fallback")
            with patch.object(self.app.state.settings, "GEMINI_EMBEDDING_MODEL", "different-model"):
                mismatched = self.client.post(endpoint, json=payload).json()["data"]
            self.assertEqual(mismatched["search_mode"], "lexical_fallback")
            self.assertEqual(provider.call_count, 4)

    def test_showcase_source_inspection_and_reverse_impact(self):
        expected = json.loads((SHOWCASE.parent / "ground_truth.json").read_text(encoding="utf-8"))
        graph = self.client.get(f"/api/v1/repos/{self.post_repo()['id']}/graph").json()["data"]
        nodes = {node["qualified_name"]: node for node in graph["nodes"]}
        fixture = expected["impact_fixture"]
        target_id = nodes[fixture["target"]]["id"]

        response = self.client.get(f"/api/v1/nodes/{target_id}")
        self.assertEqual(response.status_code, 200, response.text)
        detail = response.json()["data"]
        self.assertEqual(detail["qualified_name"], fixture["target"])
        self.assertIn("def verify_signature(", detail["body_text"])
        self.assertNotIn("embedding", detail)
        self.assertIn("services.webhook_listener.handle_webhook",
                      {caller["qualified_name"] for caller in detail["callers"]})

        impact_url = f"/api/v1/nodes/{target_id}/blast-radius"
        response = self.client.get(impact_url)
        self.assertEqual(response.status_code, 200, response.text)
        impact = response.json()["data"]
        observed_depths = {
            node["qualified_name"]: int(depth)
            for depth, group in impact["impacted_nodes_by_depth"].items() for node in group
        }
        self.assertEqual(observed_depths, fixture["upstream_minimum_depth"])
        self.assertEqual([node["route_path"] for node in impact["impacted_entrypoints"]], [fixture["entrypoint"]])
        self.assertEqual(
            {
                node["qualified_name"]
                for group in impact["impacted_test_callers_by_depth"].values() for node in group
            },
            {"tests.test_payflow.test_valid_signature", "tests.test_payflow.test_wrong_well_formed_signature"},
        )
        self.assertEqual(len(impact["affected_test_edges"]), 2)
        self.assertNotIn("unresolved_calls", impact)
        with_details = self.client.get(impact_url, params={"include_unresolved": True}).json()["data"]
        self.assertEqual(len(with_details.pop("unresolved_calls")), impact["unresolved_touch_count"])
        self.assertEqual(with_details, impact)

        first, second = expected["cycle_fixture"]["symbols"]
        cycle = self.client.get(f"/api/v1/nodes/{nodes[first]['id']}/blast-radius").json()["data"]
        cycle_names = {
            node["qualified_name"]: int(depth)
            for depth, group in cycle["impacted_nodes_by_depth"].items() for node in group
        }
        self.assertEqual(cycle_names[second], 1)
        self.assertNotIn(first, cycle_names)
        self.assertEqual(self.client.get(impact_url, params={"max_depth": 0}).status_code, 422)
        self.assertEqual(self.client.get(impact_url, params={"max_depth": 13}).status_code, 422)
        self.assertEqual(self.client.get("/api/v1/nodes/2147483647").status_code, 404)
        self.assertEqual(self.client.get("/api/v1/nodes/2147483647/blast-radius").status_code, 404)

    def test_impact_walk_uses_call_edges_in_both_steps_and_keeps_minimum_depth(self):
        source = self.app.state.settings.REPOS_IMPORT_ROOT / "diamond"
        source.mkdir()
        (source / "app.py").write_text(
            "def leaf(callback):\n    callback()\n    leaf(callback)\n"
            "def left():\n    leaf(print)\n"
            "def right():\n    leaf(print)\n"
            "def detour():\n    left()\n"
            "def root():\n    left()\n    right()\n    detour()\n"
            "def unrelated():\n    pass\n",
            encoding="utf-8",
        )
        repo = self.post_repo({"source": "diamond"})
        other_repo = self.post_repo({"source": "diamond", "refresh": True})

        def node_ids(repo_id):
            graph = self.client.get(f"/api/v1/repos/{repo_id}/graph").json()["data"]
            return {node["qualified_name"]: node["id"] for node in graph["nodes"]}

        nodes = node_ids(repo["id"])
        other = node_ids(other_repo["id"])

        async def insert_unrelated_edges():
            async with self.app.state.database.sessions.begin() as db:
                db.add_all([
                    Edge(repo_id=repo["id"], src_node_id=nodes["app.unrelated"],
                         dst_node_id=nodes["app.leaf"], kind="imports", confidence="confirmed"),
                    Edge(repo_id=repo["id"], src_node_id=nodes["app.unrelated"],
                         dst_node_id=nodes["app.left"], kind="inherits", confidence="confirmed"),
                    Edge(repo_id=repo["id"], src_node_id=other["app.unrelated"],
                         dst_node_id=nodes["app.left"], kind="calls", confidence="confirmed"),
                    Edge(repo_id=other_repo["id"], src_node_id=nodes["app.unrelated"],
                         dst_node_id=nodes["app.leaf"], kind="calls", confidence="confirmed"),
                    Edge(repo_id=repo["id"], src_node_id=nodes["app.leaf"],
                         dst_node_id=other["app.leaf"], kind="calls", confidence="confirmed"),
                ])

        self.client.portal.call(insert_unrelated_edges)
        node_url = f"/api/v1/nodes/{nodes['app.leaf']}"
        detail = self.client.get(node_url).json()["data"]
        self.assertEqual({row["qualified_name"] for row in detail["callers"]},
                         {"app.leaf", "app.left", "app.right"})
        self.assertEqual({row["node_id"] for row in detail["callees"]}, {nodes["app.leaf"]})
        search = self.client.post(f"/api/v1/repos/{repo['id']}/search", json={"query": "app.leaf"}).json()["data"]
        self.assertEqual(search["anchor_node"]["id"], nodes["app.leaf"])
        self.assertEqual(search["callers"], detail["callers"])
        self.assertEqual(search["callees"], detail["callees"])
        self.assertEqual(search["unresolved_calls"], detail["unresolved_calls"])

        response = self.client.get(f"{node_url}/blast-radius", params={"include_unresolved": True})
        self.assertEqual(response.status_code, 200, response.text)
        impact = response.json()["data"]
        self.assertEqual(
            {depth: [node["qualified_name"] for node in group]
             for depth, group in impact["impacted_nodes_by_depth"].items()},
            {"1": ["app.left", "app.right"], "2": ["app.detour", "app.root"]},
        )
        self.assertEqual({node["qualified_name"] for node in impact["inferred_roots"]}, {"app.root"})
        self.assertEqual(impact["impacted_entrypoints"], [])
        self.assertEqual(impact["unresolved_touch_count"], 1)
        self.assertEqual(impact["unresolved_calls"][0]["raw_callee_expr"], "callback()")
        self.assertEqual(len(impact["affected_edges"]), 6)

        shallow = self.client.get(f"{node_url}/blast-radius", params={"max_depth": 1}).json()["data"]
        self.assertEqual(list(shallow["impacted_nodes_by_depth"]), ["1"])
        self.assertEqual(len(shallow["affected_edges"]), 2)

    def test_embeddings_batch_and_fail_without_losing_graph(self):
        mock = AsyncMock()
        mock.embed_texts.side_effect = lambda batch: [[1.0] * 768 for _ in batch]
        with patch("backend.services.ingestion_service.GeminiProvider", return_value=mock):
            original = self.post_repo()
            enriched = self.post_repo({"embed": True})
            self.assertEqual(original["id"], enriched["id"])
            self.assertEqual(self.post_repo({"embed": True})["id"], enriched["id"])
            self.assertEqual(enriched["embedding_status"], "ready")
            self.assertEqual(enriched["embedding_model"], self.app.state.settings.GEMINI_EMBEDDING_MODEL)
            self.assertEqual([len(call.args[0]) for call in mock.embed_texts.await_args_list], [32, 24])
            self.assertEqual(self.client.portal.call(self.stored_embeddings, enriched["id"]), 56)
            mock.embed_texts.side_effect = [[[1.0] * 768] * 32, [[1.0]] * 24]
            failed = self.post_repo({"embed": True, "refresh": True})
            self.assertEqual(failed["embedding_status"], "failed")
            self.assertEqual(self.client.portal.call(self.stored_embeddings, failed["id"]), 0)
        self.assertEqual(self.client.get(f"/api/v1/repos/{failed['id']}/graph").status_code, 200)

    def test_checkout_case_requires_reviewed_symbol_and_persists_review(self):
        repo = self.post_repo()
        graph = self.client.get(f"/api/v1/repos/{repo['id']}/graph").json()["data"]
        nodes = {node["qualified_name"]: node["id"] for node in graph["nodes"]}
        target = nodes[CONTRACT["symbol"]]
        detail = self.client.get(f"/api/v1/nodes/{target}").json()["data"]
        self.assertTrue(detail["checkout_case"])
        unrelated_node = nodes["services.checkout.apply_discount"]
        with patch("backend.services.checkout_demo_service._run_checkout") as run:
            self.assertEqual(self.client.post(f"/api/v1/nodes/{unrelated_node}/chaos-runs").status_code, 409)
            run.assert_not_called()
            run.return_value = (
                "completed", "CONFIRMED_DEFECT", {"contract": CONTRACT}, ("replacement", "diff"),
            )
            response = self.client.post(f"/api/v1/nodes/{target}/chaos-runs")
        self.assertEqual(response.status_code, 201, response.text)
        recorded = response.json()["data"]
        self.assertEqual(recorded["classification"], "CONFIRMED_DEFECT")
        patch_id = recorded["patch"]["id"]
        self.assertEqual(recorded["patch"]["status"], "proposed")
        self.assertEqual(self.client.get(f"/api/v1/runs/{recorded['id']}").json()["data"], recorded)

        with patch("backend.services.checkout_demo_service._verify_checkout", return_value=(True, {})) as verify:
            verified = self.client.post(f"/api/v1/patches/{patch_id}/verify")
            repeated = self.client.post(f"/api/v1/patches/{patch_id}/verify")
            verify.assert_called_once()
        self.assertEqual(verified.status_code, 200, verified.text)
        self.assertEqual(verified.json()["data"]["status"], "verified")
        self.assertEqual(repeated.json(), verified.json())

        endpoint = f"/api/v1/repos/{repo['id']}"
        details = self.client.get(endpoint + "/deletion").json()["data"]
        self.assertEqual((details["runs"], details["patches"]), (1, 1))
        self.assertEqual(self.client.request("DELETE", endpoint, json=details).status_code, 200)
        self.assertEqual(self.client.get(f"/api/v1/runs/{recorded['id']}").status_code, 404)
        self.assertEqual(self.client.get(f"/api/v1/patches/{patch_id}/export").status_code, 404)

    @unittest.skipUnless(os.environ.get("CODESCAPE_PHASE4_DOCKER_TESTS"), "Requires the reviewed Docker image.")
    def test_reviewed_signature_run_drafts_and_verifies_a_read_only_patch(self):
        repo = self.post_repo()
        graph = self.client.get(f"/api/v1/repos/{repo['id']}/graph").json()["data"]
        node = next(node for node in graph["nodes"] if node["qualified_name"] == "services.auth.verify_signature")
        response = self.client.post(f"/api/v1/nodes/{node['id']}/chaos-runs")
        self.assertEqual(response.status_code, 202, response.text)
        run_id = response.json()["data"]["run_id"]
        run_url = f"/api/v1/runs/{run_id}"
        run = self.client.get(run_url).json()["data"]
        self.assertEqual(run["classification"], "CONFIRMED_DEFECT", run["report"])
        self.assertEqual(run["report"]["confirmation"]["matching_fresh_runs"], 2)
        containers = {
            execution["container_name"] for execution in [run["report"]["baseline"], *run["report"]["reproductions"]]
        }
        self.assertEqual(len(containers), 3)
        self.assertIsNone(run["patch"])

        async def wait_for_disconnect():
            async with asyncio.timeout(3):
                while run_id in self.app.state.log_stream.subscribers:
                    await asyncio.sleep(0.01)

        # Deliver the disconnect before TestClient cancels the ASGI scope.
        # Check cleanup while the portal and database are still available.
        with self.client.websocket_connect(run_url + "/stream?after_seq=1") as socket:
            event = socket.receive_json()
            self.assertEqual(event["seq"], 2)
            self.assertEqual(event["event"], "container_log")
            socket.close()
            self.client.portal.call(wait_for_disconnect)
        draft = self.client.post(run_url + "/patch", json={"mode": "reviewed"})
        self.assertEqual(draft.status_code, 201, draft.text)
        candidate = draft.json()["data"]
        self.assertEqual(candidate["status"], "proposed")
        patch_url = f"/api/v1/patches/{candidate['id']}"
        self.assertEqual(self.client.get(patch_url + "/export").status_code, 409)

        async def replace_diff(diff):
            async with self.app.state.database.sessions.begin() as db:
                await db.execute(update(Patch).where(Patch.id == candidate["id"]).values(unified_diff=diff))

        self.client.portal.call(replace_diff, candidate["unified_diff"] + "tampered\n")
        rejected = self.client.post(patch_url + "/verify").json()["data"]
        self.assertEqual(rejected["status"], "failed")
        self.assertIn("diff", rejected["verification_report"]["infrastructure_error"])
        self.assertEqual(self.client.get(patch_url + "/export").status_code, 409)
        self.client.portal.call(replace_diff, candidate["unified_diff"])
        verified = self.client.post(patch_url + "/verify").json()["data"]
        self.assertEqual(verified["status"], "verified", verified)
        self.assertGreater(verified["verification_seq"], rejected["verification_seq"])
        with self.client.websocket_connect(run_url + "/stream?after_seq=" + str(rejected["verification_seq"])) as stream:
            while True:
                message = stream.receive_json()
                if message["event"] == "patch_verification_completed":
                    break
            self.assertEqual(message["seq"], verified["verification_seq"])
            self.assertEqual(message["payload"]["status"], "verified")
            stream.close()
            self.client.portal.call(wait_for_disconnect)
        exported = self.client.get(patch_url + "/export")
        self.assertEqual(exported.status_code, 200)
        self.assertIn("attachment", exported.headers["Content-Disposition"])
        self.assertEqual(exported.text, candidate["unified_diff"])
        evidence = verified["verification_report"]
        self.assertTrue(evidence["integrity_ok"])
        self.assertNotIn(evidence["execution"]["container_name"], containers)
        self.assertEqual(len(evidence["execution"]["pytest"]["collected"]), 11)

    @unittest.skipUnless(os.environ.get("CODESCAPE_PHASE4_DOCKER_TESTS"), "Requires the reviewed Docker image.")
    def test_generated_src_layout_reports_advisory_failures(self):
        root = self.app.state.settings.REPOS_IMPORT_ROOT
        project = root / "measurements"
        (project / "src").mkdir(parents=True)
        (project / "tests").mkdir()
        (project / "src" / "measure.py").write_text("def scale(value):\n    return value * 2\n")
        (project / "tests" / "conftest.py").write_text(
            "import pytest\n\n@pytest.fixture\ndef measurement():\n    return 3\n"
        )
        (project / "tests" / "test_measure.py").write_text(
            "from measure import scale\n\ndef test_scale(measurement):\n    assert scale(measurement) == 6\n"
        )
        repo = self.post_repo({"source": str(project), "import_root": "src"})
        graph = self.client.get(f"/api/v1/repos/{repo['id']}/graph").json()["data"]
        target = next(node for node in graph["nodes"] if node["qualified_name"] == "measure.scale")
        endpoint = f"/api/v1/nodes/{target['id']}/chaos-runs"
        generated = "from measure import scale\n\ndef test_zero():\n    assert scale(0) == 1\n"
        with patch("backend.services.triage_service.GeminiProvider") as provider:
            provider.return_value.close = AsyncMock()
            provider.return_value.generate_chaos_test = AsyncMock(return_value=generated)
            response = self.client.post(endpoint, json={"mode": "generated", "import_root": "src"})
        self.assertEqual(response.status_code, 202, response.text)
        run_url = "/api/v1/runs/" + str(response.json()["data"]["run_id"])
        run = self.client.get(run_url).json()["data"]
        self.assertEqual(run["classification"], "BEHAVIORAL_ANOMALY", run["report"])
        self.assertEqual(run["report"]["import_roots"], ["/workspace/repo/src"])
        self.assertEqual(run["report"]["baseline_test_ids"], ["repo/tests/test_measure.py::test_scale"])
        self.assertEqual(self.client.post(run_url + "/patch", json={"mode": "reviewed"}).status_code, 409)
        with patch("backend.services.triage_service.GeminiProvider") as provider, \
                patch("backend.services.triage_service.execute") as run_sandbox:
            provider.return_value.close = AsyncMock()
            provider.return_value.generate_chaos_test = AsyncMock(return_value="def (")
            invalid = self.client.post(endpoint, json={"mode": "generated", "import_root": "src"})
            run_sandbox.assert_not_called()
        invalid_id = invalid.json()["data"]["run_id"]
        self.assertEqual(
            self.client.get(f"/api/v1/runs/{invalid_id}").json()["data"]["classification"], "INVALID_GENERATION",
        )
        with patch("backend.services.triage_service.GeminiProvider") as provider:
            provider.return_value.close = AsyncMock()
            provider.return_value.generate_chaos_test = AsyncMock(
                return_value="import unavailable_measurement_module\n\ndef test_zero():\n    assert False\n",
            )
            setup = self.client.post(endpoint, json={"mode": "generated", "import_root": "src"})
        setup_id = setup.json()["data"]["run_id"]
        self.assertEqual(
            self.client.get(f"/api/v1/runs/{setup_id}").json()["data"]["classification"], "SETUP_FAILURE",
        )

        # Exercise a real incompatible invocation and a repository frame without
        # a reviewed contract. Neither case may unlock a repair proposal.
        for invocation, expected in (("scale()", "SIGNATURE_MISMATCH"),
                                     ("scale(None)", "LOW_CONFIDENCE_DEFECT")):
            with self.subTest(invocation=invocation), patch("backend.services.triage_service.GeminiProvider") as provider:
                provider.return_value.close = AsyncMock()
                provider.return_value.generate_chaos_test = AsyncMock(
                    return_value=f"from measure import scale\n\ndef test_scale_input():\n    {invocation}\n",
                )
                response = self.client.post(endpoint, json={"mode": "generated", "import_root": "src"})
                case = "/api/v1/runs/" + str(response.json()["data"]["run_id"])
                self.assertEqual(self.client.get(case).json()["data"]["classification"], expected)
                self.assertEqual(self.client.post(case + "/patch", json={"mode": "reviewed"}).status_code, 409)

    def test_no_key_and_invalid_snapshot(self):
        with patch.object(self.app.state.settings, "GEMINI_API_KEY", None):
            unavailable = self.post_repo({"embed": True})
        self.assertEqual(unavailable["embedding_status"], "unavailable")
        self.assertEqual(self.client.portal.call(self.stored_embeddings, unavailable["id"]), 0)

        source = self.app.state.settings.REPOS_IMPORT_ROOT / "invalid"
        source.mkdir()
        (source / "broken.py").write_text("def (): ?", encoding="utf-8")
        snapshots = self.app.state.settings.REPOS_STORAGE_PATH
        original_paths = set(snapshots.iterdir())
        response = self.client.post("/api/v1/repos", json={"source": "invalid"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(set(snapshots.iterdir()), original_paths)

    def test_static_import_root_is_used_by_ingestion_api(self):
        source = self.app.state.settings.REPOS_IMPORT_ROOT / "project"
        package = source / "src" / "pkg"
        package.mkdir(parents=True)
        (package / "auth.py").write_text("def verify(): pass\n", encoding="utf-8")
        (package / "service.py").write_text("from pkg.auth import verify\nverify()\n", encoding="utf-8")
        repo = self.post_repo({"source": "project", "import_root": "src"})
        graph = self.client.get(f"/api/v1/repos/{repo['id']}/graph").json()["data"]
        nodes = {node["id"]: node for node in graph["nodes"]}
        call, = [edge for edge in graph["edges"] if edge["kind"] == "calls"]
        self.assertEqual(call["confidence"], "confirmed")
        self.assertEqual(nodes[call["dst_node_id"]]["qualified_name"], "pkg.auth.verify")
        self.assertEqual(nodes[call["dst_node_id"]]["file_path"], "src/pkg/auth.py")
        invalid = self.client.post("/api/v1/repos", json={"source": "project", "import_root": "../src"})
        self.assertEqual(invalid.status_code, 400)

    def test_cli_fixture_matches_reviewed_calls(self):
        harness = SHOWCASE.parent
        expected = json.loads((harness / "report_cli_ground_truth.json").read_text(encoding="utf-8"))
        with patch.object(self.app.state.settings, "REPOS_IMPORT_ROOT", harness):
            repo = self.post_repo({"source": expected["repository"], "import_root": expected["import_root"]})
        response = self.client.get(f"/api/v1/repos/{repo['id']}/graph")
        self.assertEqual(response.status_code, 200, response.text)
        graph = response.json()["data"]
        self.assertEqual(graph["summary"]["nodes_by_kind"], {
            "file": expected["python_files"], "function": expected["function_count"],
        })
        self.assertEqual(graph["summary"]["route_count"], expected["http_route_count"])
        names = {node["id"]: node["qualified_name"] for node in graph["nodes"]}
        for site in expected["selected_call_sites"]:
            with self.subTest(source=site["source_symbol"], expression=site["expression"]):
                observed = [
                    (names.get(edge["dst_node_id"]), edge["confidence"])
                    for edge in graph["edges"]
                    if edge["kind"] == "calls"
                    and names[edge["src_node_id"]] == site["source_symbol"]
                    and edge["raw_callee_expr"] == site["expression"]
                ]
                self.assertEqual(observed, [(site["target_symbol"], site["confidence"])])

        node_ids = {node["qualified_name"]: node["id"] for node in graph["nodes"]}
        target = node_ids["report_tool.reports.normalize"]
        impact = self.client.get(f"/api/v1/nodes/{target}/blast-radius").json()["data"]
        self.assertEqual(
            [(node["qualified_name"], node["entrypoint_kind"], node["depth"])
             for node in impact["impacted_entrypoints"]],
            [("report_tool.__main__", "cli", 3)],
        )
