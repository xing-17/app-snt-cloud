from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from engine.package.item import PYPICode
from engine.package.store import PackageMetadata


def _meta() -> PackageMetadata:
    return PackageMetadata(
        package=PYPICode(name="c", package="demo", version="1.0"),
        resolved={"version": "1.0"},
        fetched_at=datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC),
    )


class TestRoundTrip:
    def test_write_then_read(self, tmp_path: Path):
        _file = tmp_path / "m.json"
        _meta().write(_file)
        assert PackageMetadata.read(_file) == _meta()

    def test_read_gives_the_concrete_item_class(self, tmp_path: Path):
        _file = tmp_path / "m.json"
        _meta().write(_file)
        assert isinstance(PackageMetadata.read(_file).package, PYPICode)

    def test_resolved_defaults_to_empty(self):
        _m = PackageMetadata(
            package=PYPICode(name="c", package="demo"),
            fetched_at=datetime.now(UTC),
        )
        assert _m.resolved == {}

    def test_is_frozen(self):
        with pytest.raises(ValidationError):
            _meta().resolved = {}


class TestReadDamage:
    def _write(self, tmp_path: Path, data: bytes | str) -> Path:
        _file = tmp_path / "m.json"
        if isinstance(data, bytes):
            _file.write_bytes(data)
        else:
            _file.write_text(data)
        return _file

    def _valid(self) -> dict:
        return json.loads(_meta().model_dump_json())

    def test_bad_json(self, tmp_path: Path):
        with pytest.raises(ValueError, match="Unreadable metafile"):
            PackageMetadata.read(self._write(tmp_path, "{"))

    def test_bad_encoding(self, tmp_path: Path):
        with pytest.raises(ValueError, match="Unreadable metafile"):
            PackageMetadata.read(self._write(tmp_path, b"\xff\xfe\x00"))

    def test_missing_field(self, tmp_path: Path):
        _data = self._valid()
        del _data["fetched_at"]
        with pytest.raises(ValueError, match="Unreadable metafile"):
            PackageMetadata.read(self._write(tmp_path, json.dumps(_data)))

    def test_extra_field(self, tmp_path: Path):
        _data = {**self._valid(), "surprise": 1}
        with pytest.raises(ValueError, match="Unreadable metafile"):
            PackageMetadata.read(self._write(tmp_path, json.dumps(_data)))

    def test_unknown_kind(self, tmp_path: Path):
        _data = self._valid()
        _data["package"]["kind"] = "nope"
        with pytest.raises(ValueError, match="Unreadable metafile"):
            PackageMetadata.read(self._write(tmp_path, json.dumps(_data)))
