from __future__ import annotations

from typing import Any

import pulumi
import pytest

from engine.stack import program as program_module
from engine.stack.outputs import StackOutputs
from engine.stack.program import StackProgram


class _FakeContext:
    def __init__(self) -> None:
        self.injected: int = 0

    def inject_dotenv(self) -> None:
        self.injected += 1


class _FakeStack:
    def __init__(self, context: Any) -> None:
        self.context = context
        self.outputs: StackOutputs = StackOutputs({"bucket": "b1", "arn": "a1"})

    def export(self) -> None:
        self.outputs.export()


@pytest.fixture
def exported(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    _exported: dict[str, Any] = {}
    monkeypatch.setattr(pulumi, "export", _exported.__setitem__)
    return _exported


def test_run_builds_stack_with_given_context(exported: dict[str, Any]) -> None:
    _context = _FakeContext()
    _stack = StackProgram(_FakeStack, context=_context).run()  # type: ignore[arg-type]
    assert _stack.context is _context
    assert _context.injected == 1
    assert exported == {"bucket": "b1", "arn": "a1"}


def test_run_resolves_context_from_pulumi(
    monkeypatch: pytest.MonkeyPatch,
    exported: dict[str, Any],
) -> None:
    _context = _FakeContext()
    _calls: list[tuple[str, str]] = []

    def _from_stack(stack: str, project: str) -> _FakeContext:
        _calls.append((stack, project))
        return _context

    monkeypatch.setattr(pulumi, "get_stack", lambda: "snt-prod-storage-stack")
    monkeypatch.setattr(pulumi, "get_project", lambda: "storage")
    monkeypatch.setattr(program_module.StackContext, "from_stack", _from_stack)
    _program = StackProgram(_FakeStack)  # type: ignore[arg-type]
    _stack = _program.run()
    assert _calls == [("snt-prod-storage-stack", "storage")]
    assert _stack.context is _context
    assert _program.context is _context
