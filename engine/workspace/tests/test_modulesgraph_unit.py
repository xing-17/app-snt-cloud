from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from engine.workspace import (
    DependencyCycleError,
    DuplicateError,
    Module,
    NotFoundError,
)
from engine.workspace.modulesgraph import ModulesGraph

MakeModule = Callable[..., Module]


@pytest.fixture
def make(tmp_path: Path) -> MakeModule:
    _count: list[int] = [0]

    def _make(code: str, *upstream_modules: str, name: str | None = None) -> Module:
        _count[0] += 1
        _home = tmp_path / f"m{_count[0]}"
        _home.mkdir()
        _lines = [f"module:\n  code: {code}\n"]
        if name is not None:
            _lines.append(f"  name: {name}\n")
        if upstream_modules:
            _lines.append(f"  upstream_modules: [{', '.join(upstream_modules)}]\n")
        (_home / "module.yml").write_text("".join(_lines), encoding="utf-8")
        return Module(_home)

    return _make


def _codes(modules: list[Module]) -> list[str]:
    return [_m.code for _m in modules]


@pytest.fixture
def graph(make: MakeModule) -> ModulesGraph:
    # storage <- gateway <- app; solo is unrelated
    return ModulesGraph(
        [
            make("app", "gateway"),
            make("gateway", "storage"),
            make("storage"),
            make("solo"),
        ]
    )


class TestConstruction:
    def test_empty_graph_is_valid(self):
        assert ModulesGraph([]).order([]) == []

    def test_duplicate_code_raises(self, make: MakeModule):
        with pytest.raises(DuplicateError, match="'a'"):
            ModulesGraph([make("a"), make("a", name="other")])

    def test_unknown_dependency_raises_with_context(self, make: MakeModule):
        with pytest.raises(NotFoundError, match="'a' depends on unknown module 'ghost'"):
            ModulesGraph([make("a", "ghost")])

    def test_cycle_raises(self, make: MakeModule):
        with pytest.raises(DependencyCycleError, match="cycle"):
            ModulesGraph([make("a", "b"), make("b", "a")])

    def test_longer_cycle_raises(self, make: MakeModule):
        with pytest.raises(DependencyCycleError):
            ModulesGraph([make("a", "b"), make("b", "c"), make("c", "a")])

    def test_accepts_any_iterable(self, make: MakeModule):
        assert ModulesGraph(iter([make("a")])).get("a").code == "a"


class TestGet:
    def test_by_code(self, graph: ModulesGraph):
        assert graph.get("gateway").code == "gateway"

    def test_name_is_not_a_reference(self, make: MakeModule):
        with pytest.raises(NotFoundError):
            ModulesGraph([make("net", name="network")]).get("network")

    def test_unknown_raises(self, graph: ModulesGraph):
        with pytest.raises(NotFoundError):
            graph.get("nope")

    def test_dependency_by_name_raises(self, make: MakeModule):
        with pytest.raises(NotFoundError, match="unknown module 'network'"):
            ModulesGraph([make("net", name="network"), make("app", "network")])


class TestUpstreams:
    def test_direct_only_by_default(self, graph: ModulesGraph):
        assert _codes(graph.upstreams("app")) == ["gateway"]

    def test_transitive_is_in_deploy_order(self, graph: ModulesGraph):
        assert _codes(graph.upstreams("app", transitive=True)) == ["storage", "gateway"]

    def test_none(self, graph: ModulesGraph):
        assert graph.upstreams("solo", transitive=True) == []

    def test_unknown_ref_raises(self, graph: ModulesGraph):
        with pytest.raises(NotFoundError):
            graph.upstreams("nope")


class TestDownstreams:
    def test_direct_only_by_default(self, graph: ModulesGraph):
        assert _codes(graph.downstreams("storage")) == ["gateway"]

    def test_transitive_is_in_deploy_order(self, graph: ModulesGraph):
        assert _codes(graph.downstreams("storage", transitive=True)) == ["gateway", "app"]

    def test_none(self, graph: ModulesGraph):
        assert graph.downstreams("app", transitive=True) == []

    def test_diamond_is_deduplicated(self, make: MakeModule):
        _graph = ModulesGraph(
            [make("a"), make("b", "a"), make("c", "a"), make("d", "b", "c")],
        )
        assert _codes(_graph.upstreams("d", transitive=True)) == ["a", "b", "c"]
        assert _codes(_graph.downstreams("a", transitive=True)) == ["b", "c", "d"]


class TestSelect:
    def test_only_the_ref_by_default(self, graph: ModulesGraph):
        assert _codes(graph.select("gateway")) == ["gateway"]

    def test_upstream_is_transitive(self, graph: ModulesGraph):
        assert _codes(graph.select("app", upstream=True)) == ["storage", "gateway", "app"]

    def test_downstream_is_transitive(self, graph: ModulesGraph):
        assert _codes(graph.select("storage", downstream=True)) == ["storage", "gateway", "app"]

    def test_both_sides_in_deploy_order(self, graph: ModulesGraph):
        assert _codes(graph.select("gateway", upstream=True, downstream=True)) == [
            "storage",
            "gateway",
            "app",
        ]

    def test_unrelated_module_alone(self, graph: ModulesGraph):
        assert _codes(graph.select("solo", upstream=True, downstream=True)) == ["solo"]

    def test_diamond_is_deduplicated(self, make: MakeModule):
        _graph = ModulesGraph(
            [make("a"), make("b", "a"), make("c", "a"), make("d", "b", "c")],
        )
        assert _codes(_graph.select("b", upstream=True, downstream=True)) == ["a", "b", "d"]

    def test_unknown_ref_raises(self, graph: ModulesGraph):
        with pytest.raises(NotFoundError):
            graph.select("nope")


class TestOrder:
    def test_pulls_in_upstreams_first(self, graph: ModulesGraph):
        assert _codes(graph.order(["app"])) == ["storage", "gateway", "app"]

    def test_without_deps_keeps_requested_but_honours_indirect_order(self, graph: ModulesGraph):
        _result = graph.order(["app", "storage"], expand=False)
        assert _codes(_result) == ["storage", "app"]

    def test_dedupes_repeated_refs(self, make: MakeModule):
        _graph = ModulesGraph([make("net"), make("app", "net")])
        assert _codes(_graph.order(["net", "net", "app"])) == ["net", "app"]

    def test_unrelated_module_alone(self, graph: ModulesGraph):
        assert _codes(graph.order(["solo"])) == ["solo"]

    def test_unknown_ref_raises(self, graph: ModulesGraph):
        with pytest.raises(NotFoundError):
            graph.order(["nope"])

    def test_is_stable_between_calls(self, graph: ModulesGraph):
        assert _codes(graph.order(["app", "solo"])) == _codes(graph.order(["solo", "app"]))


class TestRorder:
    def test_pulls_in_downstreams_first(self, graph: ModulesGraph):
        assert _codes(graph.order(["storage"], reverse=True)) == ["app", "gateway", "storage"]

    def test_does_not_pull_in_upstreams(self, graph: ModulesGraph):
        assert _codes(graph.order(["gateway"], reverse=True)) == ["app", "gateway"]

    def test_without_downstreams_keeps_requested_in_reverse_order(self, graph: ModulesGraph):
        _result = graph.order(["storage", "app"], reverse=True, expand=False)
        assert _codes(_result) == ["app", "storage"]

    def test_is_the_reverse_of_order_for_the_same_selection(self, graph: ModulesGraph):
        _refs = ["app", "gateway", "storage"]
        assert _codes(graph.order(_refs, reverse=True)) == _codes(graph.order(_refs))[::-1]

    def test_dedupes_repeated_refs(self, make: MakeModule):
        _graph = ModulesGraph([make("net"), make("app", "net")])
        assert _codes(_graph.order(["net", "net"], reverse=True)) == ["app", "net"]

    def test_unrelated_module_alone(self, graph: ModulesGraph):
        assert _codes(graph.order(["solo"], reverse=True)) == ["solo"]

    def test_unknown_ref_raises(self, graph: ModulesGraph):
        with pytest.raises(NotFoundError):
            graph.order(["nope"], reverse=True)
