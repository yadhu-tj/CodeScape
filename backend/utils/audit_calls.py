"""Read-only call-origin audit. No imported project is loaded or executed."""
import argparse
import ast
import builtins
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys

from ..services.python_graph import ImportTarget, PythonGraph, _dotted, analyze_snapshot, named
from ..services.repository_snapshot import snapshot_content_hash


BUILTINS = {key for key, value in vars(builtins).items() if callable(value)}


def classify_calls(graph: PythonGraph):
    """Yield diagnostic labels, never new traversal edges or confidence changes."""
    roots = {module.split(".")[0] for module in graph.modules}
    roots.update(module.split(".")[1] for module in graph.modules if module.startswith("src."))
    local_names = {s.qualified_name.split(".")[-1] for s in graph.symbols if s.kind != "file"}
    refs = (r for r in graph.references if r.kind == "calls")
    for (scope, call, hidden), ref in zip(graph.calls, refs, strict=True):
        if ref.destination is not None:
            yield ref, "resolved"
            continue
        fn = named(call, "function")
        parts = _dotted(fn)
        if not parts:
            yield ref, "indirect"
            continue
        root = parts[0]
        if root in hidden:
            yield ref, "unknown"
            continue
        bindings = graph._bindings(scope, root, call.start_byte)
        imported = graph._unique(bindings)
        if isinstance(imported, ImportTarget):
            module = imported.name.split(".")[0]
            if module in roots or module == "<outside-package>":
                label = "internal_candidate"
            elif module in sys.stdlib_module_names:
                label = "stdlib"
            else:
                label = "external_import"
        elif (not bindings and len(parts) == 1 and root in BUILTINS
              and not graph._bindings(scope, root, None) and not graph._bindings(scope, "*", None)):
            label = "builtin"
        elif parts[-1] in local_names:
            label = "name_match"
        elif len(parts) == 1 and bindings:
            label = "indirect"
        else:
            label = "unknown"
        yield ref, label


# Independent Python AST evidence, indexed by source position instead of graph
# IDs. Only straightforward, unambiguous syntax enters the measured subset.
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
DEFS = (*FUNCTIONS, ast.ClassDef)


def _definitions(body):
    counts = Counter(node.name for node in body if isinstance(node, DEFS))
    return {node.name: node for node in body if isinstance(node, DEFS) and counts[node.name] == 1}


def _body_nodes(fn):
    stack = list(fn.body)
    while stack:
        node = stack.pop()
        if isinstance(node, (*DEFS, ast.Lambda, ast.ListComp, ast.DictComp, ast.SetComp, ast.GeneratorExp)):
            continue
        yield node
        stack.extend(ast.iter_child_nodes(node))


def _expected(files):
    modules = defaultdict(list)
    definitions = {}
    members = {}
    for path, tree in files.items():
        definitions[path] = _definitions(tree.body)
        for obj in definitions[path].values():
            if isinstance(obj, ast.ClassDef):
                members[obj] = _definitions(obj.body)
        name = path.removesuffix(".py").replace("/", ".").removesuffix(".__init__")
        modules[name].append(path)
        if name.startswith("src."):
            modules[name[4:]].append(path)
    for path, tree in files.items():
        visible = {name: (path, node) for name, node in definitions[path].items()}
        blocked = set()
        for stmt in tree.body:
            if isinstance(stmt, ast.ImportFrom) and not stmt.level:
                paths = modules.get(stmt.module, [])
                for alias in stmt.names:
                    key = alias.asname or alias.name
                    if key in visible or len(paths) != 1 or alias.name not in definitions[paths[0]]:
                        blocked.add(key)
                    else:
                        visible[key] = (paths[0], definitions[paths[0]][alias.name])
            elif isinstance(stmt, ast.Import):
                blocked.update(a.asname or a.name.split(".")[0] for a in stmt.names)
            elif isinstance(stmt, (ast.Assign, ast.AnnAssign)):
                blocked.update(n.id for n in ast.walk(stmt) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store))
        for name in blocked:
            visible.pop(name, None)

        for obj in definitions[path].values():
            cls = obj if isinstance(obj, ast.ClassDef) else None
            functions = members[cls].values() if cls else [obj]
            for fn in functions:
                if not isinstance(fn, FUNCTIONS):
                    continue
                params = [*fn.args.posonlyargs, *fn.args.args, *fn.args.kwonlyargs]
                shadowed = {p.arg for p in params}
                shadowed.update(p.arg for p in (fn.args.vararg, fn.args.kwarg) if p)
                nodes = list(_body_nodes(fn))
                writes = {n.id for n in nodes if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del))}
                for node in nodes:
                    if isinstance(node, (ast.Import, ast.ImportFrom)):
                        writes.update(a.asname or a.name.split(".")[0] for a in node.names)
                    elif isinstance(node, ast.ExceptHandler) and node.name:
                        writes.add(node.name)
                shadowed.update(writes)
                receivers = {}
                if cls and params and params[0].arg == "self" and "self" not in writes:
                    receivers["self"] = (path, cls)
                for param in params:
                    if isinstance(param.annotation, ast.Name) and param.arg not in writes:
                        annotated = visible.get(param.annotation.id)
                        if annotated and isinstance(annotated[1], ast.ClassDef):
                            receivers[param.arg] = annotated
                for call in nodes:
                    if not isinstance(call, ast.Call):
                        continue
                    f = call.func
                    if isinstance(f, ast.Name) and f.id not in shadowed and f.id in visible:
                        source, target = visible[f.id]
                        yield path, call, "direct", source, target
                    elif isinstance(f, ast.Attribute):
                        owner = None
                        if isinstance(f.value, ast.Name):
                            owner = receivers.get(f.value.id)
                            category = "self" if f.value.id == "self" else "typed"
                        elif isinstance(f.value, ast.Call) and isinstance(f.value.func, ast.Name):
                            key = f.value.func.id
                            if key not in shadowed:
                                owner = visible.get(key)
                            category = "constructed"
                        if owner and isinstance(owner[1], ast.ClassDef):
                            method = members[owner[1]].get(f.attr)
                            if isinstance(method, FUNCTIONS):
                                yield path, call, category, owner[0], method


def check_internal(graph, items):
    files = {s.file_path: ast.parse(s.body_text) for s in graph.symbols if s.kind == "file"}
    actual = {}
    for index, ((_, node, _), (ref, _)) in enumerate(zip(graph.calls, items, strict=True)):
        start, end = node.start_point, node.end_point
        key = (graph.symbols[ref.source].file_path, start.row + 1, start.column, end.row + 1, end.column)
        actual[key] = index
    counts = defaultdict(Counter)
    misses = set()
    for path, call, category, source, target in _expected(files):
        index = actual.get((path, call.lineno, call.col_offset, call.end_lineno, call.end_col_offset))
        if index is None:
            outcome = "missed"
        elif items[index][0].destination is None:
            outcome = "missed"
            misses.add(index)
        else:
            dst = graph.symbols[items[index][0].destination]
            start = min([target.lineno, *(d.lineno for d in target.decorator_list)])
            outcome = "matched" if (dst.file_path, dst.start_line) == (source, start) else "different"
        counts[category][outcome] += 1
    return dict(counts), misses


def audit(graph: PythonGraph, *, include_sites: bool = False):
    items = list(classify_calls(graph))
    checks, misses = check_internal(graph, items)
    for index in misses:
        items[index] = (items[index][0], "internal_miss")
    report = {
        "counts": dict(Counter(label for _, label in items)),
        "internal_checks": checks,
    }
    if include_sites:
        report["unresolved"] = [
            {"path": graph.symbols[ref.source].file_path, "line": ref.line,
             "column_bytes": node.start_point.column, "category": label}
            for (_, node, _), (ref, label) in zip(graph.calls, items, strict=True)
            if ref.destination is None
        ]
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--import-root", default=".")
    parser.add_argument("--sites", action="store_true", help="Include unresolved locations without source text")
    args = parser.parse_args()
    path = args.snapshot.absolute()
    if snapshot_content_hash(path, path.parent) != args.sha256:
        parser.error("Snapshot fingerprint mismatch")
    graph = analyze_snapshot(path, args.import_root)
    graph.resolve_references()
    print(json.dumps(audit(graph, include_sites=args.sites), indent=2))


if __name__ == "__main__":
    main()
