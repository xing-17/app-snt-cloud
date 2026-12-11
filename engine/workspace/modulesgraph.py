from __future__ import annotations

from collections.abc import Iterable
from graphlib import (
    CycleError,
    TopologicalSorter,
)

from ._errors import (
    DependencyCycleError,
    DuplicateError,
    NotFoundError,
)
from .module import Module


class ModulesGraph:
    """
    Dependency graph of modules, built from each module's `upstream_modules`.

    The whole graph is validated on construction, so a bad definition fails
    early instead of in the middle of a deployment.

    Args:
    ----------
        modules (Iterable[Module]):
            Raises DuplicateError if two modules share a code, NotFoundError if a
            `upstream_modules` entry matches no module, DependencyCycleError on a cycle

    Methods:
    ----------
        get (Module):
            e.g. `graph.get("network")`; `ref` is a code;
            raises NotFoundError
        upstreams (list[Module]):
            e.g. `graph.upstreams("app", transitive=True)`; modules `ref` depends on
        downstreams (list[Module]):
            e.g. `graph.downstreams("storage")`; modules that depend on `ref`
        select (list[Module]):
            e.g. `graph.select("app", upstream=True)`; `ref` and, if asked, all it
            depends on and all that depends on it, in deploy order
        order (list[Module]):
            e.g. `graph.order(["app"])`; deploy order, upstreams first;
            `graph.order(["storage"], reverse=True)`; destroy order, downstreams first;
            `expand=True` also pulls in everything the refs depend on (everything
            that depends on them if `reverse`), `False` keeps only the refs but
            still honours indirect dependencies

    """

    def __init__(
        self,
        modules: Iterable[Module],
    ) -> None:
        self._modules: dict[str, Module] = {}

        # Load in modules and check for duplicates
        for _module in modules:
            if _module.code in self._modules:
                _msg: str = f"Duplicate module code '{_module.code}'"
                raise DuplicateError(_msg)
            else:
                self._modules[_module.code] = _module

        # store both upstream and downstream relationships
        self._upstreams: dict[str, set[str]] = {_c: set() for _c in self._modules}
        self._downstreams: dict[str, set[str]] = {_c: set() for _c in self._modules}
        for _code, _module in self._modules.items():
            for _ref in _module.profile.upstream_modules:
                _dep: str = self._resolve(_ref, owner=_code)
                self._upstreams[_code].add(_dep)
                self._downstreams[_dep].add(_code)

        self._rank: dict[str, int] = self._rank_modules()

    def _resolve(
        self,
        ref: str,
        owner: str | None = None,
    ) -> str:
        """Resolve a module reference to its code."""
        if ref in self._modules:
            return ref
        if owner is not None:
            _msg: str = f"Module '{owner}' depends on unknown module '{ref}'"
        else:
            _msg: str = f"Module not found: '{ref}'"
        raise NotFoundError(_msg)

    def _rank_modules(self) -> dict[str, int]:
        """Rank modules topologically so that each module comes after all it depends on."""
        _sorter: TopologicalSorter[str] = TopologicalSorter()
        for _code in sorted(self._upstreams):
            _sorter.add(_code, *sorted(self._upstreams[_code]))
        try:
            _order: list[str] = list(_sorter.static_order())
        except CycleError as e:
            _msg: str = f"Module dependency cycle: {' -> '.join(e.args[1])}"
            raise DependencyCycleError(_msg) from e
        _result: dict[str, int] = {}
        for _idx, _code in enumerate(_order):
            _result[_code] = _idx
        return _result

    def _reach(
        self,
        code: str,
        edges: dict[str, set[str]],
    ) -> set[str]:
        """Return all codes reachable from `code` following `edges`."""
        _seen: set[str] = set()
        _todo: list[str] = list(edges[code])
        while _todo:
            _next: str = _todo.pop()
            if _next not in _seen:
                _seen.add(_next)
                _todo.extend(edges[_next])
        return _seen

    def _sorted(
        self,
        codes: Iterable[str],
    ) -> list[Module]:
        """
        Modules for `codes`, deduplicated and sorted by deploy rank.

        """
        _result: list[Module] = []
        for _c in sorted(set(codes), key=self._rank.__getitem__):
            _result.append(self._modules[_c])
        return _result

    def get(
        self,
        ref: str,
    ) -> Module:
        """Look up a module by code."""
        _resolved: str = self._resolve(ref)
        return self._modules[_resolved]

    def upstreams(
        self,
        ref: str,
        transitive: bool = False,
    ) -> list[Module]:
        """
        Get upstream modules for the given reference.

        Args:
        ----------
            ref (str):
                The module reference to get upstreams for.
            transitive (bool, optional):
                Whether to include transitive upstreams. Defaults to False.

        Returns:
        ----------
            list[Module]:
                Upstream modules for the given reference.
        """
        _code: str = self._resolve(ref)
        if transitive:
            _reached: set[str] = self._reach(
                code=_code,
                edges=self._upstreams,
            )
            return self._sorted(_reached)
        return self._sorted(self._upstreams[_code])

    def downstreams(
        self,
        ref: str,
        transitive: bool = False,
    ) -> list[Module]:
        """
        Get downstream modules for the given reference.

        Args:
        ----------
            ref (str):
                The module reference to get downstreams for.
            transitive (bool, optional):
                Whether to include transitive downstreams. Defaults to False.

        Returns:
        ----------
            list[Module]:
                Downstream modules for the given reference.
        """
        _code: str = self._resolve(ref)
        if transitive:
            _reached: set[str] = self._reach(
                code=_code,
                edges=self._downstreams,
            )
            return self._sorted(_reached)
        return self._sorted(self._downstreams[_code])

    def select(
        self,
        ref: str,
        upstream: bool = False,
        downstream: bool = False,
    ) -> list[Module]:
        """
        `ref` plus, if asked, all its transitive upstreams and downstreams.

        Returns:
        ----------
            list[Module]:
                Modules in deploy order, upstreams first

        """
        _code: str = self._resolve(ref)
        _selected: set[str] = {_code}
        if upstream:
            _selected |= self._reach(_code, self._upstreams)
        if downstream:
            _selected |= self._reach(_code, self._downstreams)
        return self._sorted(_selected)

    def order(
        self,
        refs: Iterable[str],
        reverse: bool = False,
        expand: bool = True,
    ) -> list[Module]:
        """
        Order `refs` for deploy (upstreams first) or destroy (downstreams first).

        Sorting any subset by the global rank keeps indirect dependencies in order
        too, even when the modules between them are not selected.

        Args:
        ----------
            refs (Iterable[str]):
                Codes of the modules to order
            reverse (bool):
                False for deploy order, True for destroy order, default is False
            expand (bool):
                Whether to pull in related modules: upstreams when deploying,
                downstreams when destroying, default is True

        Returns:
        ----------
            list[Module]:
                Modules in deploy order, or in destroy order if `reverse`

        """
        _selected: set[str] = set()
        for _ref in refs:
            _resolved: str = self._resolve(_ref)
            _selected.add(_resolved)
        if expand:
            if reverse:
                _edges: dict[str, set[str]] = self._downstreams
            else:
                _edges: dict[str, set[str]] = self._upstreams
            for _code in list(_selected):
                _selected |= self._reach(_code, _edges)
        _result: list[Module] = self._sorted(_selected)
        if reverse:
            _result.reverse()
        return _result
