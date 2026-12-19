"""Self-tests of the static call-graph walker (`tests/call_graph.py`, design `home-and-api-reference-followups`,
decision 8) on a small package written to `tmp_path` with its own sink, the class `pkg.sink.Client`."""

from __future__ import annotations

import textwrap
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.call_graph import CallGraph

FILES = {
    "__init__.py": "",
    "sink.py": """
        class Client:
            @classmethod
            def make(cls):
                return cls()
    """,
    "svc/__init__.py": """
        from .impl import open_client as reexported
    """,
    "svc/impl.py": """
        from ..sink import Client

        def open_client():
            return Client()

        def open_by_method():
            return Client.make()
    """,
    "jobs.py": """
        from pkg.svc.impl import open_client

        app = object()

        @app.task
        def fetch_task():
            return open_client()

        @app.task(bind=True)
        def bound_task(self):
            return open_client()
    """,
    "a.py": """
        import pkg.svc.impl as m
        from pkg import svc as s
        from pkg.svc import reexported as g
        from pkg.sink import Client
        from pkg.jobs import fetch_task

        from .svc import reexported as rel

        def helper():
            return m.open_client()

        def same_module():
            return helper()

        def module_alias():
            return m.open_by_method()

        def from_import_abs():
            return g()

        def from_import_rel():
            return rel()

        def via_package():
            return s.reexported()

        class Service:
            def run(self):
                return self._open()

            def _open(self):
                return g()

            def other(self):
                return 1

        class Child(Service):
            def go(self):
                return self._open()

        def class_method_ref():
            return Service._open(None)

        def class_ref():
            return Service

        def callback():
            return run_in_threadpool(helper)

        def depends_default(x=Depends(helper)):
            return x

        def local_import():
            from pkg.svc.impl import open_client as oc

            return oc()

        def nested():
            def inner():
                return helper()

            return inner

        def in_lambda():
            return lambda: helper()

        def enqueue():
            fetch_task.delay()

        def call_task():
            return fetch_task()

        def annotated(x: Client) -> Client:
            y: Client = x
            return y

        def untyped(source):
            return source.open_client()

        def clean():
            return Service.other

        def to_clean():
            return clean()
    """,
}


@pytest.fixture
def graph(tmp_path: Path) -> CallGraph:
    root = tmp_path / "pkg"
    for name, body in FILES.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(body), "utf-8")
    return CallGraph(root, "pkg", sinks=["pkg.sink.Client"], stop=["pkg.sink"])


def test_follows_a_helper_in_the_same_module(graph):
    assert graph.reaches("pkg.a.helper") and graph.reaches("pkg.a.same_module")


def test_follows_module_aliases_and_imports_through_a_re_export(graph):
    assert graph.reaches("pkg.a.module_alias")  # `m.f()` with `import pkg.svc.impl as m`, to `Client.make`
    assert graph.reaches("pkg.a.from_import_abs")  # `from pkg.svc import reexported as g`
    assert graph.reaches("pkg.a.from_import_rel")  # `from .svc import reexported as rel`
    assert graph.reaches("pkg.a.via_package")  # `s.reexported()` with `from pkg import svc as s`
    assert graph.resolve("pkg.svc.reexported") == "pkg.svc.impl.open_client"


def test_follows_self_and_class_methods(graph):
    assert graph.reaches("pkg.a.Service.run")  # `self._open()`
    assert graph.reaches("pkg.a.Child.go")  # inherited
    assert graph.reaches("pkg.a.class_method_ref")  # `Service._open`
    assert not graph.reaches("pkg.a.Service.other")


def test_follows_a_class_reference_to_its_methods(graph):
    assert "pkg.a.Service._open" in graph.edges("pkg.a.Service")
    assert graph.reaches("pkg.a.class_ref")


def test_follows_callbacks_and_depends_defaults(graph):
    assert graph.reaches("pkg.a.callback")  # `run_in_threadpool(helper)`
    assert graph.reaches("pkg.a.depends_default")  # `Depends(helper)`


def test_follows_an_import_inside_a_function(graph):
    assert graph.reaches("pkg.a.local_import")


def test_a_nested_function_is_part_of_its_parent(graph):
    assert graph.reaches("pkg.a.nested") and graph.reaches("pkg.a.in_lambda")
    inner = SimpleNamespace(__module__="pkg.a", __qualname__="nested.<locals>.inner")
    assert graph.key_of(inner) == "pkg.a.nested"
    assert graph.key_of(SimpleNamespace(__module__="other", __qualname__="f")) is None


def test_stops_at_a_celery_task(graph):
    assert graph.tasks == {"pkg.jobs.fetch_task", "pkg.jobs.bound_task"}
    assert not graph.reaches("pkg.a.enqueue")  # `task.delay(...)`
    assert not graph.reaches("pkg.a.call_task")
    assert graph.reaches("pkg.jobs.fetch_task")  # a task given as a starting point is walked


def test_an_annotation_is_not_an_edge(graph):
    assert graph.edges("pkg.a.annotated") == frozenset()
    assert not graph.reaches("pkg.a.annotated")


def test_a_method_of_an_untyped_parameter_is_not_followed(graph):
    """The documented limit: `source.open_client()` on a parameter is not resolved. A change to this is deliberate."""
    assert graph.edges("pkg.a.untyped") == frozenset()
    assert not graph.reaches("pkg.a.untyped")


def test_a_function_that_never_reaches_the_sink(graph):
    assert not graph.reaches("pkg.a.clean") and not graph.reaches("pkg.a.to_clean")
    assert graph.chain("pkg.a.to_clean") is None


def test_answers_the_chain_from_start_to_sink(graph):
    assert graph.chain("pkg.a.same_module") == [
        "pkg.a.same_module",
        "pkg.a.helper",
        "pkg.svc.impl.open_client",
        "pkg.sink.Client",
    ]
    assert graph.chain("pkg.a.enqueue") is None
