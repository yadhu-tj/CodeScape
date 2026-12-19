"""Call-origin diagnostics must not affect traversal or trust a spelling alone."""
from dataclasses import replace
import unittest

from backend.tests.test_phase2_ingestion import parse
from backend.utils.audit_calls import audit, classify_calls


class CallAuditTests(unittest.TestCase):
    def test_origins_and_shadowing(self):
        graph = parse({"app.py": """
from pathlib import Path as P
import vendor as v
import local
def send(): pass
def run(callback, obj):
    len([])
    P()
    v.send()
    local.missing()
    callback()
    obj.send()
    obj.other()
    send()
def shadow(len):
    len([])
""", "local.py": "pass"})
        before = list(graph.references)
        self.assertEqual([label for _, label in classify_calls(graph)], [
            "builtin", "stdlib", "external_import", "internal_candidate",
            "indirect", "name_match", "unknown", "resolved", "indirect",
        ])
        report = audit(graph, include_sites=True)
        self.assertEqual(len(report["unresolved"]), 8)
        self.assertEqual(set(report["unresolved"][0]), {"path", "line", "column_bytes", "category"})
        self.assertEqual(graph.references, before)

    def test_nested_call_positions_and_src_layout(self):
        files = {"lib.py": "class C:\n    def send(self): pass\n",
                 "test.py": "from lib import C\ndef f(c: C): C().send(); c.send()\n"}
        self.assertEqual(audit(parse(files))["internal_checks"], {
            "direct": {"matched": 1}, "constructed": {"matched": 1}, "typed": {"matched": 1},
        })
        files["src/lib.py"] = files.pop("lib.py")
        result = audit(parse(files))
        self.assertEqual(result["counts"], {"resolved": 3})
        graph = parse(files)
        graph.references = [replace(ref, destination=None, confidence="unresolved")
                            if ref.kind == "calls" else ref for ref in graph.references]
        result = audit(graph)
        self.assertEqual(result["counts"], {"internal_miss": 3})
        self.assertEqual(result["internal_checks"], {
            "direct": {"missed": 1}, "constructed": {"missed": 1}, "typed": {"missed": 1},
        })

    def test_other_target_and_duplicate_definition(self):

        graph = parse({"m.py": """
def x(): pass
def y(): pass
def z(): pass
def z(): pass
def run(): x(); z()
"""})
        graph.references[0] = replace(graph.references[0], destination=2)
        self.assertEqual(audit(graph)["internal_checks"], {"direct": {"different": 1}})
