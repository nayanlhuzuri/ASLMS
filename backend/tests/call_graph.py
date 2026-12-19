"""A static call graph of a Python package, for tests (design `home-and-api-reference-followups`, decisions 8 and 9).

Every module of the package is parsed once with `ast`. A node is a definition of the package: a top-level function,
a class or a method (`module.func`, `module.Class`, `module.Class.method`). A node's edges are the names in its body
and its parameter defaults that resolve to definitions of the package:

- the module's own top-level definitions;
- `from ... import ... as ...` (absolute and relative), followed through re-exports;
- `import a.b as m`, then `m.f`;
- `Class.method`, and `self.method` / `cls.method` inside a class (also inherited from a class of the package).

A call, a callback passed as an argument (`run_in_threadpool(f)`, `partial(f)`) and a `Depends(f)` default are all
references, so all are edges. Imports inside a function body count. Annotations are not edges, and neither are
decorators. A class reference follows the class's methods, its bases and its body outside the methods; a nested
function or lambda is part of the function it is in.

The walk stops at the boundary: a function decorated as a Celery task (`@app.task`, `@celery_app.task`,
`shared_task`) is not followed from another node, because what it does runs in the worker, and the modules named in
`stop` (the integration layer) are not walked. A task given as a starting point is walked.

The limits: a call on an object whose type the code does not name (a method of a parameter, `getattr`, `importlib`,
dispatch tables, `super()`) is not followed, and a reference in a branch that never runs is counted.
"""

from __future__ import annotations

import ast
from collections import deque
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path

MAX_ALIAS_DEPTH = 32


def _chain(node: ast.AST) -> list[str] | None:
    """`a.b.c` as `["a", "b", "c"]`; None when the base is not a plain name."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    parts.append(node.id)
    return parts[::-1]


def _is_task(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    for dec in fn.decorator_list:
        target = dec.func if isinstance(dec, ast.Call) else dec
        parts = _chain(target)
        if parts and (parts[-1] == "shared_task" or (len(parts) > 1 and parts[-1] == "task")):
            return True
    return False


class _Refs(ast.NodeVisitor):
    """The dotted names referenced in a body, with annotations and decorators left out."""

    def __init__(self) -> None:
        self.names: list[list[str]] = []
        self.imports: list[ast.Import | ast.ImportFrom] = []

    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, ast.Load):
            self.names.append([node.id])

    def visit_Attribute(self, node: ast.Attribute) -> None:
        parts = _chain(node)
        if parts is not None:
            if isinstance(node.ctx, ast.Load):
                self.names.append(parts)
            return
        self.visit(node.value)

    def visit_arg(self, node: ast.arg) -> None:  # the annotation is not an edge
        return

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        self.visit(node.target)
        if node.value is not None:
            self.visit(node.value)

    def _function(self, node: ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda) -> None:
        self.visit(node.args)
        if isinstance(node, ast.Lambda):
            self.visit(node.body)
        else:
            for stmt in node.body:
                self.visit(stmt)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._function(node)

    def visit_Lambda(self, node: ast.Lambda) -> None:
        self._function(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        for base in node.bases:
            self.visit(base)
        for stmt in node.body:
            self.visit(stmt)

    def visit_Import(self, node: ast.Import) -> None:
        self.imports.append(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        self.imports.append(node)

    def visit_Constant(self, node: ast.Constant) -> None:  # strings are not references
        return


class CallGraph:
    """The package's definitions and the edges between them; `sinks` are keys of definitions (a class stands for its
    methods too); `stop` are module prefixes not walked."""

    def __init__(self, root: Path, package: str, *, sinks: Iterable[str], stop: Iterable[str] = ()) -> None:
        self.package = package
        self.sinks = tuple(sinks)
        self.stop = tuple(stop)
        self.modules: dict[str, ast.Module] = {}
        self.packages: set[str] = set()
        self.aliases: dict[str, dict[str, str]] = {}
        self.funcs: dict[str, ast.FunctionDef | ast.AsyncFunctionDef] = {}
        self.classes: dict[str, ast.ClassDef] = {}
        self.module_of: dict[str, str] = {}
        self.class_of: dict[str, str] = {}
        self.tasks: set[str] = set()
        for path in sorted(root.rglob("*.py")):
            rel = path.relative_to(root).with_suffix("")
            parts = list(rel.parts)
            if parts[-1] == "__init__":
                parts = parts[:-1]
                self.packages.add(".".join([package, *parts]))
            name = ".".join([package, *parts])
            self.modules[name] = ast.parse(path.read_text("utf-8"), filename=str(path))
        for name, tree in self.modules.items():
            self.aliases[name] = {}
            for stmt in self._top(tree.body):
                if isinstance(stmt, (ast.Import, ast.ImportFrom)):
                    self.aliases[name].update(self._import_aliases(name, stmt))
                elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    self._add_func(f"{name}.{stmt.name}", stmt, name, None)
                elif isinstance(stmt, ast.ClassDef):
                    self._add_class(f"{name}.{stmt.name}", stmt, name)
        self._edges: dict[str, frozenset[str]] = {}
        self._reaching: set[str] | None = None

    # ---------- indexing ----------

    @staticmethod
    def _top(body: list[ast.stmt]) -> Iterator[ast.stmt]:
        """Module-level statements, also inside `if`, `try` and `with` blocks."""
        for stmt in body:
            if isinstance(stmt, ast.If):
                yield from CallGraph._top(stmt.body)
                yield from CallGraph._top(stmt.orelse)
            elif isinstance(stmt, ast.Try):
                yield from CallGraph._top(stmt.body)
                for handler in stmt.handlers:
                    yield from CallGraph._top(handler.body)
                yield from CallGraph._top(stmt.orelse)
                yield from CallGraph._top(stmt.finalbody)
            elif isinstance(stmt, ast.With):
                yield from CallGraph._top(stmt.body)
            else:
                yield stmt

    def _add_func(
        self, key: str, node: ast.FunctionDef | ast.AsyncFunctionDef, module: str, cls: str | None
    ) -> None:
        self.funcs[key] = node
        self.module_of[key] = module
        if cls is not None:
            self.class_of[key] = cls
        if _is_task(node):
            self.tasks.add(key)

    def _add_class(self, key: str, node: ast.ClassDef, module: str) -> None:
        self.classes[key] = node
        self.module_of[key] = module
        for stmt in self._top(node.body):
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self._add_func(f"{key}.{stmt.name}", stmt, module, key)
            elif isinstance(stmt, ast.ClassDef):
                self._add_class(f"{key}.{stmt.name}", stmt, module)

    def _import_aliases(self, module: str, stmt: ast.Import | ast.ImportFrom) -> dict[str, str]:
        out: dict[str, str] = {}
        if isinstance(stmt, ast.Import):
            for alias in stmt.names:
                if alias.asname:
                    out[alias.asname] = alias.name
                else:
                    head = alias.name.split(".")[0]
                    out[head] = head
            return out
        if stmt.level:
            base = module if module in self.packages else module.rpartition(".")[0]
            for _ in range(stmt.level - 1):
                base = base.rpartition(".")[0]
            source = f"{base}.{stmt.module}" if stmt.module else base
        else:
            source = stmt.module or ""
        for alias in stmt.names:
            if alias.name != "*":
                out[alias.asname or alias.name] = f"{source}.{alias.name}"
        return out

    # ---------- resolution ----------

    def _method(self, cls: str, name: str, seen: frozenset[str] = frozenset()) -> str | None:
        """`cls.name` as the key of a method of the class or of one of its bases in the package."""
        if f"{cls}.{name}" in self.funcs:
            return f"{cls}.{name}"
        if cls in seen:
            return None
        node = self.classes[cls]
        module = self.module_of[cls]
        for base in node.bases:
            parts = _chain(base)
            target = self._resolve_parts(parts, module, {}, None) if parts else None
            if target in self.classes:
                found = self._method(target, name, seen | {cls})
                if found:
                    return found
        return None

    def resolve(self, dotted: str, depth: int = 0) -> str | None:
        """A dotted name to the key of a definition (function, class, method) or a module of the package; None
        for anything outside it or not found."""
        if depth > MAX_ALIAS_DEPTH or not (dotted == self.package or dotted.startswith(self.package + ".")):
            return None
        parts = dotted.split(".")
        for i in range(len(parts), 0, -1):
            head = ".".join(parts[:i])
            rest = parts[i:]
            if head in self.funcs:
                return head
            if head in self.classes:
                return head if not rest else self._method(head, rest[0])
            if head in self.modules:
                if not rest:
                    return head
                target = self.aliases[head].get(rest[0])
                if target is None:
                    return None
                return self.resolve(".".join([target, *rest[1:]]), depth + 1)
        return None

    def _resolve_parts(
        self, parts: list[str], module: str, local: dict[str, str], cls: str | None
    ) -> str | None:
        first, rest = parts[0], parts[1:]
        if first in ("self", "cls") and cls is not None:
            if not rest:
                return None
            return self._method(cls, rest[0])
        if first in local:
            base = local[first]
        elif f"{module}.{first}" in self.funcs or f"{module}.{first}" in self.classes:
            base = f"{module}.{first}"
        elif first in self.aliases[module]:
            base = self.aliases[module][first]
        else:
            return None
        return self.resolve(".".join([base, *rest]))

    # ---------- edges ----------

    def edges(self, key: str) -> frozenset[str]:
        """The definitions a node refers to."""
        if key in self._edges:
            return self._edges[key]
        out: set[str] = set()
        module = self.module_of.get(key)
        if module is not None and not self._stopped(key):
            refs = _Refs()
            if key in self.funcs:
                node = self.funcs[key]
                refs.visit(node.args)
                for stmt in node.body:
                    refs.visit(stmt)
                cls = self.class_of.get(key)
            else:
                node = self.classes[key]
                for base in node.bases:
                    refs.visit(base)
                for stmt in node.body:
                    if not isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                        refs.visit(stmt)
                out.update(k for k, c in self.class_of.items() if c == key)
                cls = key
            local: dict[str, str] = {}
            for imp in refs.imports:
                local.update(self._import_aliases(module, imp))
            for parts in refs.names:
                target = self._resolve_parts(parts, module, local, cls)
                if target is not None and target not in self.modules and target != key:
                    out.add(target)
        self._edges[key] = frozenset(out)
        return self._edges[key]

    def _stopped(self, key: str) -> bool:
        module = self.module_of.get(key, "")
        return any(module == s or module.startswith(s + ".") for s in self.stop)

    def is_sink(self, key: str) -> bool:
        return any(key == s or key.startswith(s + ".") for s in self.sinks)

    def _walkable(self, key: str) -> bool:
        """A node the walk goes through when it is reached from another node."""
        return key not in self.tasks and not self._stopped(key) and not self.is_sink(key)

    # ---------- the walk ----------

    def definitions(self) -> Iterator[str]:
        """Every function, method and class key."""
        yield from self.funcs
        yield from self.classes

    def functions(self) -> Iterator[str]:
        """Every function and method key."""
        yield from self.funcs

    def _reaching_set(self) -> set[str]:
        """The walkable nodes from which the sink is reached, by a walk backwards from the sinks."""
        if self._reaching is None:
            back: dict[str, set[str]] = {}
            for key in self.definitions():
                for target in self.edges(key):
                    back.setdefault(target, set()).add(key)
            reaching: set[str] = set()
            todo = deque(k for k in [*self.definitions()] if self.is_sink(k))
            done = set(todo)
            while todo:
                for pred in back.get(todo.popleft(), ()):
                    if pred not in done and self._walkable(pred):
                        done.add(pred)
                        reaching.add(pred)
                        todo.append(pred)
            self._reaching = reaching
        return self._reaching

    def reaches(self, *starts: str) -> bool:
        """Whether the walk from any start reaches a sink (a start that is a task is walked)."""
        reaching = self._reaching_set()
        return any(
            s in reaching or any(t in reaching or self.is_sink(t) for t in self.edges(s)) for s in starts
        )

    def chain(self, *starts: str) -> list[str] | None:
        """The shortest path from a start to a sink, for a message; None when none is reached."""
        parent: dict[str, str | None] = {s: None for s in starts}
        todo = deque(starts)
        while todo:
            key = todo.popleft()
            if self.is_sink(key):
                path = [key]
                while parent[path[-1]] is not None:
                    path.append(parent[path[-1]])  # type: ignore[arg-type]
                return path[::-1]
            if parent[key] is not None and not self._walkable(key) and not self.is_sink(key):
                continue
            for target in sorted(self.edges(key)):
                if target not in parent:
                    parent[target] = key
                    todo.append(target)
        return None

    def key_of(self, obj: Callable | object) -> str | None:
        """A Python callable to its key: a function defined inside another one is taken as its outermost enclosing
        function; None when it is not of the package."""
        func = getattr(obj, "func", None)  # functools.partial
        if func is not None and not hasattr(obj, "__qualname__"):
            obj = func
        if not hasattr(obj, "__qualname__"):
            obj = type(obj)
        module = getattr(obj, "__module__", "") or ""
        if not (module == self.package or module.startswith(self.package + ".")):
            return None
        qual = obj.__qualname__.split(".<locals>")[0]
        return f"{module}.{qual}"
